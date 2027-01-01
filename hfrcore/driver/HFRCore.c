/* HFRCore kernel driver (HFRCore.sys)
 * Dynamic-analysis helper for HFRCraft.
 * Provides: process module enumeration (PEB), image base, cross-process reads
 * and cross-process writes (memory freeze / edit / code patching).
 * It deliberately exposes NO thread, NO hook and NO hide primitives.
 * Writes validate the destination is a user-mode address and only ever touch
 * the one range described by the request; page protection is restored after a
 * copy that had to flip it.
 */
#include <ntifs.h>
#include <ntstrsafe.h>

#define HFRO_DEVICE_NAME   L"\\Device\\HFRCore"
#define HFRO_SYMLINK_NAME  L"\\DosDevices\\HFRCore"
#define HFRO_POOL_TAG      'ORFH'
#define HFRO_MAX_READ      (1024u * 1024u)
#define HFRO_MAX_MODULES   2048u
#define HFRO_NAME_CHARS    260

#define HFRO_FN_PING          0x800
#define HFRO_FN_MODULE_COUNT  0x801
#define HFRO_FN_MODULE_GET    0x802
#define HFRO_FN_READ          0x803
#define HFRO_FN_BASE          0x804
#define HFRO_FN_WRITE         0x805

#define HFRO_IOCTL(fn) CTL_CODE(FILE_DEVICE_UNKNOWN, fn, METHOD_BUFFERED, FILE_ANY_ACCESS)
#define HFRO_IOCTL_PING          HFRO_IOCTL(HFRO_FN_PING)
#define HFRO_IOCTL_MODULE_COUNT  HFRO_IOCTL(HFRO_FN_MODULE_COUNT)
#define HFRO_IOCTL_MODULE_GET    HFRO_IOCTL(HFRO_FN_MODULE_GET)
#define HFRO_IOCTL_READ          HFRO_IOCTL(HFRO_FN_READ)
#define HFRO_IOCTL_BASE          HFRO_IOCTL(HFRO_FN_BASE)
#define HFRO_IOCTL_WRITE         HFRO_IOCTL(HFRO_FN_WRITE)

typedef struct _HFRO_PID_REQ {
    ULONG Pid;
    ULONG Reserved;
} HFRO_PID_REQ, *PHFRO_PID_REQ;

typedef struct _HFRO_MODULE_REQ {
    ULONG Pid;
    ULONG Index;
} HFRO_MODULE_REQ, *PHFRO_MODULE_REQ;

typedef struct _HFRO_READ_REQ {
    ULONG Pid;
    ULONG Reserved;
    ULONG64 Base;
    ULONG Size;
    ULONG Reserved2;
} HFRO_READ_REQ, *PHFRO_READ_REQ;

/* WRITE input is HFRO_WRITE_REQ immediately followed by Size raw bytes. */
typedef struct _HFRO_WRITE_REQ {
    ULONG Pid;
    ULONG Reserved;
    ULONG64 Base;
    ULONG Size;
    ULONG Reserved2;
} HFRO_WRITE_REQ, *PHFRO_WRITE_REQ;

#pragma pack(push, 8)
typedef struct _HFRO_MODULE_RESP {
    ULONG Index;
    ULONG Total;
    ULONG64 Base;
    ULONG64 Entry;
    ULONG Size;
    ULONG Flags;              /* 1 = MEM_IMAGE */
    WCHAR Name[HFRO_NAME_CHARS];
    WCHAR Path[HFRO_NAME_CHARS];
} HFRO_MODULE_RESP, *PHFRO_MODULE_RESP;

typedef struct _HFRO_BASE_RESP {
    ULONG Pid;
    ULONG Reserved;
    ULONG64 ImageBase;
    ULONG64 Peb;
    WCHAR ImageName[16];
} HFRO_BASE_RESP, *PHFRO_BASE_RESP;
#pragma pack(pop)

typedef struct _HFRO_PEB_LDR_DATA_MIN {
    ULONG Length;
    UCHAR Initialized;
    PVOID SsHandle;
    LIST_ENTRY InLoadOrderModuleList;
    LIST_ENTRY InMemoryOrderModuleList;
    LIST_ENTRY InInitializationOrderModuleList;
} HFRO_PEB_LDR_DATA_MIN;

/* PEB: ImageBaseAddress at +0x10, Ldr at +0x18 on x64 and x86 */
#ifdef _WIN64
#define HFRO_PEB_IMAGE_BASE 0x10
#define HFRO_PEB_LDR        0x18
#define HFRO_LDR_INMEM_OFF  0x10
#define HFRO_LDR_DLLBASE    0x30
#define HFRO_LDR_ENTRY      0x38
#define HFRO_LDR_SIZE       0x40
#define HFRO_LDR_FULLNAME   0x48
#define HFRO_LDR_BASENAME   0x58
#else
#define HFRO_PEB_IMAGE_BASE 0x08
#define HFRO_PEB_LDR        0x0C
#define HFRO_LDR_INMEM_OFF  0x08
#define HFRO_LDR_DLLBASE    0x18
#define HFRO_LDR_ENTRY      0x1C
#define HFRO_LDR_SIZE       0x20
#define HFRO_LDR_FULLNAME   0x24
#define HFRO_LDR_BASENAME   0x2C
#endif

/* MmCopyVirtualMemory is exported by ntoskrnl but not declared in the
 * Windows 11 26100 WDK ntifs.h/ntddk.h headers, so declare it here. */
NTSTATUS
NTAPI
MmCopyVirtualMemory(
    _In_ PEPROCESS SourceProcess,
    _In_ PVOID SourceAddress,
    _In_ PEPROCESS TargetProcess,
    _Out_ PVOID TargetAddress,
    _In_ SIZE_T BufferSize,
    _In_ KPROCESSOR_MODE PreviousMode,
    _Out_ PSIZE_T ReturnSize
    );

/* Also missing from the WDK 26100 km headers (warning C4013 otherwise). */
NTSTATUS
NTAPI
ZwProtectVirtualMemory(
    _In_ HANDLE ProcessHandle,
    _Inout_ PVOID *BaseAddress,
    _Inout_ PSIZE_T RegionSize,
    _In_ ULONG NewProtect,
    _Out_ PULONG OldProtect
    );

typedef PPEB (NTAPI *PFN_PS_GET_PROCESS_PEB)(PEPROCESS);
typedef PVOID (NTAPI *PFN_PS_GET_SECTION_BASE)(PEPROCESS);
typedef PCHAR (NTAPI *PFN_PS_GET_IMAGE_FILE_NAME)(PEPROCESS);

static PFN_PS_GET_PROCESS_PEB g_GetPeb = NULL;
static PFN_PS_GET_SECTION_BASE g_GetSectionBase = NULL;
static PFN_PS_GET_IMAGE_FILE_NAME g_GetImageName = NULL;

static PVOID
HfroResolve(PCWSTR name)
{
    UNICODE_STRING us;
    RtlInitUnicodeString(&us, name);
    return MmGetSystemRoutineAddress(&us);
}

static PEPROCESS
HfroLookupProcess(ULONG pid, NTSTATUS *status)
{
    PEPROCESS process = NULL;
    *status = PsLookupProcessByProcessId((HANDLE)(ULONG_PTR)pid, &process);
    if (!NT_SUCCESS(*status) || process == NULL) {
        *status = STATUS_INVALID_CID;
        return NULL;
    }
    return process;
}

static VOID
HfroCopyUnicode(WCHAR *dst, SIZE_T dstChars, const UNICODE_STRING *src)
{
    SIZE_T count;
    if (dstChars == 0) {
        return;
    }
    dst[0] = L'\0';
    if (src == NULL || src->Buffer == NULL || src->Length == 0) {
        return;
    }
    count = src->Length / sizeof(WCHAR);
    if (count >= dstChars) {
        count = dstChars - 1;
    }
    RtlStringCchCopyNW(dst, dstChars, src->Buffer, count);
}

/* Walk the PEB loader list. Caller must attach to the target process. */
static ULONG
HfroCountModules(PEPROCESS process)
{
    ULONG count = 0;
    __try {
        PPEB peb = g_GetPeb ? g_GetPeb(process) : NULL;
        HFRO_PEB_LDR_DATA_MIN *ldr;
        LIST_ENTRY *head, *cur;
        if (peb == NULL) {
            return 0;
        }
        ldr = *(HFRO_PEB_LDR_DATA_MIN **)((PUCHAR)peb + HFRO_PEB_LDR);
        if (ldr == NULL) {
            return 0;
        }
        head = &ldr->InMemoryOrderModuleList;
        cur = head->Flink;
        while (cur != head && count < HFRO_MAX_MODULES) {
            count++;
            cur = cur->Flink;
            if (cur == NULL) {
                break;
            }
        }
    }
    __except (EXCEPTION_EXECUTE_HANDLER) {
        return 0;
    }
    return count;
}

static NTSTATUS
HfroGetModule(PEPROCESS process, ULONG index, PHFRO_MODULE_RESP resp)
{
    NTSTATUS status = STATUS_NOT_FOUND;
    ULONG i = 0;
    __try {
        PPEB peb = g_GetPeb ? g_GetPeb(process) : NULL;
        HFRO_PEB_LDR_DATA_MIN *ldr;
        LIST_ENTRY *head, *cur;
        if (peb == NULL) {
            return STATUS_NOT_SUPPORTED;
        }
        ldr = *(HFRO_PEB_LDR_DATA_MIN **)((PUCHAR)peb + HFRO_PEB_LDR);
        if (ldr == NULL) {
            return STATUS_NOT_FOUND;
        }
        head = &ldr->InMemoryOrderModuleList;
        cur = head->Flink;
        while (cur != head && cur != NULL) {
            if (i == index) {
                PUCHAR entry = (PUCHAR)cur - HFRO_LDR_INMEM_OFF;
                UNICODE_STRING *full = (UNICODE_STRING *)(entry + HFRO_LDR_FULLNAME);
                UNICODE_STRING *base = (UNICODE_STRING *)(entry + HFRO_LDR_BASENAME);
                resp->Index = index;
                resp->Base = (ULONG64)(*(PVOID *)(entry + HFRO_LDR_DLLBASE));
                resp->Entry = (ULONG64)(*(PVOID *)(entry + HFRO_LDR_ENTRY));
                resp->Size = *(ULONG *)(entry + HFRO_LDR_SIZE);
                resp->Flags = 1;
                HfroCopyUnicode(resp->Name, HFRO_NAME_CHARS, base);
                HfroCopyUnicode(resp->Path, HFRO_NAME_CHARS, full);
                status = STATUS_SUCCESS;
                break;
            }
            i++;
            cur = cur->Flink;
        }
    }
    __except (EXCEPTION_EXECUTE_HANDLER) {
        return STATUS_ACCESS_VIOLATION;
    }
    return status;
}

static NTSTATUS
HfroReadProcessMemory(ULONG pid, ULONG64 base, PVOID out, ULONG size, PULONG_PTR done)
{
    NTSTATUS status;
    PEPROCESS process = HfroLookupProcess(pid, &status);
    SIZE_T copied = 0;
    PVOID buffer;
    if (process == NULL) {
        return status;
    }
    if (size == 0 || size > HFRO_MAX_READ || base == 0) {
        ObDereferenceObject(process);
        return STATUS_INVALID_PARAMETER;
    }
    buffer = ExAllocatePool2(POOL_FLAG_NON_PAGED, size, HFRO_POOL_TAG);
    if (buffer == NULL) {
        ObDereferenceObject(process);
        return STATUS_INSUFFICIENT_RESOURCES;
    }
    status = MmCopyVirtualMemory(process, (PVOID)(ULONG_PTR)base,
                                 PsGetCurrentProcess(), buffer, size,
                                 KernelMode, &copied);
    if (NT_SUCCESS(status)) {
        RtlCopyMemory(out, buffer, copied);
        *done = copied;
    }
    ExFreePoolWithTag(buffer, HFRO_POOL_TAG);
    ObDereferenceObject(process);
    return status;
}

/*
 * Write Size bytes from a caller-supplied kernel copy into the target process.
 * MmCopyVirtualMemory refuses read-only pages (.text, .rdata), so when the
 * direct copy fails we attach to the target, temporarily flip the covering
 * pages to PAGE_EXECUTE_READWRITE, copy, and restore the original protection.
 * The destination must be canonical user-mode memory below the x64 user limit.
 */
static NTSTATUS
HfroWriteProcessMemory(ULONG pid, ULONG64 base, const VOID *data, ULONG size, PULONG_PTR done)
{
    NTSTATUS status;
    PEPROCESS process = HfroLookupProcess(pid, &status);
    SIZE_T copied = 0;
    PVOID buffer;
    if (process == NULL) {
        return status;
    }
    if (size == 0 || size > HFRO_MAX_READ || base == 0 ||
        base >= 0x00007FFFFFFF0000ull || base + (ULONG64)size > 0x00007FFFFFFF0000ull) {
        ObDereferenceObject(process);
        return STATUS_INVALID_PARAMETER;
    }
    buffer = ExAllocatePool2(POOL_FLAG_NON_PAGED, size, HFRO_POOL_TAG);
    if (buffer == NULL) {
        ObDereferenceObject(process);
        return STATUS_INSUFFICIENT_RESOURCES;
    }
    RtlCopyMemory(buffer, data, size);
    status = MmCopyVirtualMemory(PsGetCurrentProcess(), buffer, process,
                                 (PVOID)(ULONG_PTR)base, size, KernelMode, &copied);
    if (!NT_SUCCESS(status)) {
        KAPC_STATE apc;
        PVOID protectBase = (PVOID)(ULONG_PTR)(base & ~(ULONG64)0xFFF);
        SIZE_T protectSize = (SIZE_T)(size + (ULONG)(base & 0xFFF));
        ULONG oldProtect = 0;
        NTSTATUS protectStatus;

        protectSize = (protectSize + 0xFFF) & ~(SIZE_T)0xFFF;
        KeStackAttachProcess(process, &apc);
        protectStatus = ZwProtectVirtualMemory((HANDLE)(LONG_PTR)-1, &protectBase,
                                              &protectSize, PAGE_EXECUTE_READWRITE, &oldProtect);
        if (NT_SUCCESS(protectStatus)) {
            copied = 0;
            status = MmCopyVirtualMemory(PsGetCurrentProcess(), buffer, process,
                                         (PVOID)(ULONG_PTR)base, size, KernelMode, &copied);
            {
                ULONG ignored = 0;
                ZwProtectVirtualMemory((HANDLE)(LONG_PTR)-1, &protectBase, &protectSize,
                                       oldProtect, &ignored);
            }
        }
        KeUnstackDetachProcess(&apc);
    }
    if (NT_SUCCESS(status)) {
        *done = copied;
    }
    ExFreePoolWithTag(buffer, HFRO_POOL_TAG);
    ObDereferenceObject(process);
    return status;
}

static NTSTATUS
HfroDispatch(PDEVICE_OBJECT DeviceObject, PIRP Irp)
{
    PIO_STACK_LOCATION stack;
    ULONG code, inLen, outLen;
    PVOID buffer;
    NTSTATUS status = STATUS_INVALID_DEVICE_REQUEST;
    ULONG_PTR info = 0;

    UNREFERENCED_PARAMETER(DeviceObject);
    stack = IoGetCurrentIrpStackLocation(Irp);
    code = stack->Parameters.DeviceIoControl.IoControlCode;
    inLen = stack->Parameters.DeviceIoControl.InputBufferLength;
    outLen = stack->Parameters.DeviceIoControl.OutputBufferLength;
    buffer = Irp->AssociatedIrp.SystemBuffer;

    switch (code) {
    case HFRO_IOCTL_PING: {
        if (outLen >= sizeof(ULONG) * 2 && buffer != NULL) {
            ULONG *out = (ULONG *)buffer;
            out[0] = 0x48524631; /* 'HFR1' */
            out[1] = 0x00010001; /* interface version 1.1: adds HFRO_IOCTL_WRITE */
            info = sizeof(ULONG) * 2;
            status = STATUS_SUCCESS;
        } else {
            status = STATUS_BUFFER_TOO_SMALL;
        }
        break;
    }
    case HFRO_IOCTL_MODULE_COUNT: {
        PHFRO_PID_REQ req = (PHFRO_PID_REQ)buffer;
        NTSTATUS st;
        PEPROCESS process;
        KAPC_STATE apc;
        ULONG count = 0;
        if (req == NULL || inLen < sizeof(HFRO_PID_REQ) || outLen < sizeof(ULONG)) {
            status = STATUS_BUFFER_TOO_SMALL;
            break;
        }
        process = HfroLookupProcess(req->Pid, &st);
        if (process == NULL) {
            status = st;
            break;
        }
        KeStackAttachProcess(process, &apc);
        count = HfroCountModules(process);
        KeUnstackDetachProcess(&apc);
        ObDereferenceObject(process);
        *(ULONG *)buffer = count;
        info = sizeof(ULONG);
        status = STATUS_SUCCESS;
        break;
    }
    case HFRO_IOCTL_MODULE_GET: {
        PHFRO_MODULE_REQ req = (PHFRO_MODULE_REQ)buffer;
        NTSTATUS st;
        PEPROCESS process;
        KAPC_STATE apc;
        HFRO_MODULE_RESP local;
        if (req == NULL || inLen < sizeof(HFRO_MODULE_REQ) || outLen < sizeof(HFRO_MODULE_RESP)) {
            status = STATUS_BUFFER_TOO_SMALL;
            break;
        }
        process = HfroLookupProcess(req->Pid, &st);
        if (process == NULL) {
            status = st;
            break;
        }
        RtlZeroMemory(&local, sizeof(local));
        KeStackAttachProcess(process, &apc);
        local.Total = HfroCountModules(process);
        status = HfroGetModule(process, req->Index, &local);
        KeUnstackDetachProcess(&apc);
        ObDereferenceObject(process);
        if (NT_SUCCESS(status)) {
            RtlCopyMemory(buffer, &local, sizeof(local));
            info = sizeof(local);
        }
        break;
    }
    case HFRO_IOCTL_READ: {
        PHFRO_READ_REQ req = (PHFRO_READ_REQ)buffer;
        ULONG_PTR copied = 0;
        if (req == NULL || inLen < sizeof(HFRO_READ_REQ) || outLen < req->Size || req->Size == 0) {
            status = STATUS_BUFFER_TOO_SMALL;
            break;
        }
        if (req->Size > outLen) {
            status = STATUS_BUFFER_TOO_SMALL;
            break;
        }
        status = HfroReadProcessMemory(req->Pid, req->Base, buffer, req->Size, &copied);
        if (NT_SUCCESS(status)) {
            info = copied;
        }
        break;
    }
    case HFRO_IOCTL_BASE: {
        PHFRO_PID_REQ req = (PHFRO_PID_REQ)buffer;
        NTSTATUS st;
        PEPROCESS process;
        PHFRO_BASE_RESP resp = (PHFRO_BASE_RESP)buffer;
        if (req == NULL || inLen < sizeof(HFRO_PID_REQ) || outLen < sizeof(HFRO_BASE_RESP)) {
            status = STATUS_BUFFER_TOO_SMALL;
            break;
        }
        process = HfroLookupProcess(req->Pid, &st);
        if (process == NULL) {
            status = st;
            break;
        }
        RtlZeroMemory(resp, sizeof(*resp));
        resp->Pid = req->Pid;
        resp->ImageBase = g_GetSectionBase ? (ULONG64)(ULONG_PTR)g_GetSectionBase(process) : 0;
        resp->Peb = g_GetPeb ? (ULONG64)(ULONG_PTR)g_GetPeb(process) : 0;
        if (g_GetImageName) {
            ANSI_STRING ansi;
            WCHAR wide[16];
            RtlInitAnsiString(&ansi, g_GetImageName(process));
            wide[0] = L'\0';
            /* bounded manual conversion */
            {
                ULONG n = 0;
                while (n < 15 && ansi.Buffer != NULL && ansi.Buffer[n] != 0) {
                    wide[n] = (WCHAR)(UCHAR)ansi.Buffer[n];
                    n++;
                }
                wide[n] = L'\0';
                RtlStringCchCopyW(resp->ImageName, 16, wide);
            }
        }
        ObDereferenceObject(process);
        info = sizeof(*resp);
        status = STATUS_SUCCESS;
        break;
    }
    case HFRO_IOCTL_WRITE: {
        PHFRO_WRITE_REQ req = (PHFRO_WRITE_REQ)buffer;
        ULONG_PTR copied = 0;
        if (req == NULL || inLen < sizeof(HFRO_WRITE_REQ) || req->Size == 0 ||
            req->Size > HFRO_MAX_READ || inLen < sizeof(HFRO_WRITE_REQ) + req->Size) {
            status = STATUS_BUFFER_TOO_SMALL;
            break;
        }
        status = HfroWriteProcessMemory(req->Pid, req->Base,
                                        (PUCHAR)buffer + sizeof(HFRO_WRITE_REQ),
                                        req->Size, &copied);
        if (NT_SUCCESS(status)) {
            info = copied;
        }
        break;
    }
    default:
        status = STATUS_INVALID_DEVICE_REQUEST;
        break;
    }

    Irp->IoStatus.Status = status;
    Irp->IoStatus.Information = info;
    IoCompleteRequest(Irp, IO_NO_INCREMENT);
    return status;
}

static NTSTATUS
HfroCreateClose(PDEVICE_OBJECT DeviceObject, PIRP Irp)
{
    UNREFERENCED_PARAMETER(DeviceObject);
    Irp->IoStatus.Status = STATUS_SUCCESS;
    Irp->IoStatus.Information = 0;
    IoCompleteRequest(Irp, IO_NO_INCREMENT);
    return STATUS_SUCCESS;
}

static VOID
HfroUnload(PDRIVER_OBJECT DriverObject)
{
    UNICODE_STRING link;
    RtlInitUnicodeString(&link, HFRO_SYMLINK_NAME);
    IoDeleteSymbolicLink(&link);
    if (DriverObject->DeviceObject != NULL) {
        IoDeleteDevice(DriverObject->DeviceObject);
    }
}

NTSTATUS
DriverEntry(PDRIVER_OBJECT DriverObject, PUNICODE_STRING RegistryPath)
{
    NTSTATUS status;
    PDEVICE_OBJECT device = NULL;
    UNICODE_STRING devName, linkName;

    UNREFERENCED_PARAMETER(RegistryPath);

    g_GetPeb = (PFN_PS_GET_PROCESS_PEB)HfroResolve(L"PsGetProcessPeb");
    g_GetSectionBase = (PFN_PS_GET_SECTION_BASE)HfroResolve(L"PsGetProcessSectionBaseAddress");
    g_GetImageName = (PFN_PS_GET_IMAGE_FILE_NAME)HfroResolve(L"PsGetProcessImageFileName");

    RtlInitUnicodeString(&devName, HFRO_DEVICE_NAME);
    status = IoCreateDevice(DriverObject, 0, &devName, FILE_DEVICE_UNKNOWN,
                            FILE_DEVICE_SECURE_OPEN, FALSE, &device);
    if (!NT_SUCCESS(status)) {
        return status;
    }
    RtlInitUnicodeString(&linkName, HFRO_SYMLINK_NAME);
    status = IoCreateSymbolicLink(&linkName, &devName);
    if (!NT_SUCCESS(status)) {
        IoDeleteDevice(device);
        return status;
    }

    DriverObject->MajorFunction[IRP_MJ_CREATE] = HfroCreateClose;
    DriverObject->MajorFunction[IRP_MJ_CLOSE] = HfroCreateClose;
    DriverObject->MajorFunction[IRP_MJ_DEVICE_CONTROL] = HfroDispatch;
    DriverObject->DriverUnload = HfroUnload;
    device->Flags |= DO_BUFFERED_IO;
    device->Flags &= ~DO_DEVICE_INITIALIZING;
    return STATUS_SUCCESS;
}
