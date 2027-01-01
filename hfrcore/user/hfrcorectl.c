/* hfrcorectl - HFRCore user-mode client.
 * Talks to \\.\HFRCore when the driver is loaded, otherwise falls back to
 * ReadProcessMemory/WriteProcessMemory (ring3). Dumps mapped modules and hidden
 * PE images from private memory so HFRCraft can decompile dynamically loaded
 * code, and offers a raw byte write for memory freeze / edit / code patches.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winioctl.h>
#include <tlhelp32.h>
#include <psapi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <wchar.h>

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

#define HFRO_MAX_READ (1024u * 1024u)
#define HFRO_NAME_CHARS 260

#pragma pack(push, 8)
typedef struct { ULONG Pid; ULONG Reserved; } HFRO_PID_REQ;
typedef struct { ULONG Pid; ULONG Index; } HFRO_MODULE_REQ;
typedef struct { ULONG Pid; ULONG Reserved; ULONG64 Base; ULONG Size; ULONG Reserved2; } HFRO_READ_REQ;
typedef struct { ULONG Pid; ULONG Reserved; ULONG64 Base; ULONG Size; ULONG Reserved2; } HFRO_WRITE_REQ;
typedef struct {
    ULONG Index; ULONG Total; ULONG64 Base; ULONG64 Entry; ULONG Size; ULONG Flags;
    WCHAR Name[HFRO_NAME_CHARS]; WCHAR Path[HFRO_NAME_CHARS];
} HFRO_MODULE_RESP;
typedef struct { ULONG Pid; ULONG Reserved; ULONG64 ImageBase; ULONG64 Peb; WCHAR ImageName[16]; } HFRO_BASE_RESP;
#pragma pack(pop)

static HANDLE g_dev = INVALID_HANDLE_VALUE;
static HANDLE g_proc = NULL;
static DWORD g_pid = 0;

static BOOL DriverOpen(void) {
    g_dev = CreateFileW(L"\\\\.\\HFRCore", GENERIC_READ | GENERIC_WRITE,
                        FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL);
    return g_dev != INVALID_HANDLE_VALUE;
}

static BOOL DriverIoctl(DWORD code, void *in, DWORD inLen, void *out, DWORD outLen, DWORD *ret) {
    DWORD bytes = 0;
    BOOL ok = DeviceIoControl(g_dev, code, in, inLen, out, outLen, &bytes, NULL);
    if (ret) *ret = bytes;
    return ok;
}

static BOOL ReadMem(uint64_t addr, void *buf, SIZE_T size) {
    if (size == 0) return FALSE;
    if (g_dev != INVALID_HANDLE_VALUE) {
        SIZE_T done = 0;
        while (done < size) {
            SIZE_T chunk = size - done;
            DWORD got = 0;
            if (chunk > HFRO_MAX_READ) chunk = HFRO_MAX_READ;
            unsigned char *tmp = (unsigned char *)malloc(sizeof(HFRO_READ_REQ) + chunk);
            if (!tmp) return FALSE;
            HFRO_READ_REQ *req = (HFRO_READ_REQ *)tmp;
            req->Pid = g_pid;
            req->Base = addr + done;
            req->Size = (ULONG)chunk;
            req->Reserved = 0;
            req->Reserved2 = 0;
            if (!DriverIoctl(HFRO_IOCTL_READ, tmp, sizeof(HFRO_READ_REQ), tmp, (DWORD)chunk, &got) || got == 0) {
                free(tmp);
                return FALSE;
            }
            memcpy((unsigned char *)buf + done, tmp, got);
            free(tmp);
            done += got;
            if (got < chunk) return FALSE;
        }
        return TRUE;
    }
    SIZE_T got = 0;
    return ReadProcessMemory(g_proc, (LPCVOID)(uintptr_t)addr, buf, size, &got) && got == size;
}

/*
 * Raw write: ring0 path sends HFRO_WRITE_REQ followed by the payload in one
 * buffered IOCTL (chunked at 1 MB); ring3 path flips page protection to
 * PAGE_EXECUTE_READWRITE around WriteProcessMemory and restores it.
 */
static BOOL WriteMem(uint64_t addr, const void *buf, SIZE_T size) {
    if (size == 0) return FALSE;
    if (g_dev != INVALID_HANDLE_VALUE) {
        SIZE_T done = 0;
        while (done < size) {
            SIZE_T chunk = size - done;
            DWORD sent = 0;
            unsigned char *tmp;
            HFRO_WRITE_REQ *req;
            if (chunk > HFRO_MAX_READ) chunk = HFRO_MAX_READ;
            tmp = (unsigned char *)malloc(sizeof(HFRO_WRITE_REQ) + chunk);
            if (!tmp) return FALSE;
            req = (HFRO_WRITE_REQ *)tmp;
            req->Pid = g_pid;
            req->Reserved = 0;
            req->Base = addr + done;
            req->Size = (ULONG)chunk;
            req->Reserved2 = 0;
            memcpy(tmp + sizeof(HFRO_WRITE_REQ), (const unsigned char *)buf + done, chunk);
            if (!DriverIoctl(HFRO_IOCTL_WRITE, tmp, (DWORD)(sizeof(HFRO_WRITE_REQ) + chunk), NULL, 0, &sent)) {
                free(tmp);
                return FALSE;
            }
            free(tmp);
            done += chunk;
        }
        return TRUE;
    }
    {
        DWORD oldProtect = 0, ignored = 0;
        SIZE_T written = 0;
        BOOL flipped = VirtualProtectEx(g_proc, (LPVOID)(uintptr_t)addr, size, PAGE_EXECUTE_READWRITE, &oldProtect);
        BOOL ok = WriteProcessMemory(g_proc, (LPVOID)(uintptr_t)addr, buf, size, &written) && written == size;
        if (flipped) VirtualProtectEx(g_proc, (LPVOID)(uintptr_t)addr, size, oldProtect, &ignored);
        return ok;
    }
}

static int HexNibble(wchar_t c) {
    if (c >= L'0' && c <= L'9') return (int)(c - L'0');
    if (c >= L'a' && c <= L'f') return (int)(c - L'a') + 10;
    if (c >= L'A' && c <= L'F') return (int)(c - L'A') + 10;
    return -1;
}

static BOOL ReadU32(uint64_t addr, uint32_t *v) { return ReadMem(addr, v, 4); }
static BOOL ReadU16(uint64_t addr, uint16_t *v) { return ReadMem(addr, v, 2); }
static BOOL ReadU64(uint64_t addr, uint64_t *v) { return ReadMem(addr, v, 8); }

/* ---- PE validation / dump helpers ---- */
typedef struct {
    uint64_t base;
    uint32_t sizeOfImage;
    uint32_t sizeOfHeaders;
    uint16_t numSections;
    uint16_t optMagic;
    uint32_t cliRva;   /* data directory 14 (CLI header), 0 when absent */
    struct {
        uint32_t va;
        uint32_t rawSize;
        uint32_t rawPtr;
        uint32_t virtSize;
    } sec[96];
} PeInfo;

static BOOL PeParse(uint64_t base, PeInfo *pi) {
    unsigned char dos[64];
    uint32_t lfanew = 0;
    unsigned char nt[24 + 240];
    uint16_t machine = 0, numSec = 0, optSize = 0;
    uint32_t sizeImage = 0, sizeHeaders = 0;
    uint16_t magic = 0;
    memset(pi, 0, sizeof(*pi));
    if (!ReadMem(base, dos, sizeof(dos))) return FALSE;
    if (dos[0] != 'M' || dos[1] != 'Z') return FALSE;
    memcpy(&lfanew, dos + 0x3C, 4);
    if (lfanew < 0x40 || lfanew > 0x1000) return FALSE;
    if (!ReadMem(base + lfanew, nt, sizeof(nt))) return FALSE;
    if (nt[0] != 'P' || nt[1] != 'E' || nt[2] != 0 || nt[3] != 0) return FALSE;
    memcpy(&machine, nt + 4, 2);
    memcpy(&numSec, nt + 6, 2);
    memcpy(&optSize, nt + 20, 2);
    if (numSec == 0 || numSec > 96 || optSize < 0x70) return FALSE;
    memcpy(&magic, nt + 24, 2);
    if (magic != 0x10B && magic != 0x20B) return FALSE;
    memcpy(&sizeImage, nt + 24 + 56, 4);
    memcpy(&sizeHeaders, nt + 24 + 60, 4);
    if (sizeImage < 0x1000 || sizeImage > 0x40000000u) return FALSE;
    if (sizeHeaders < 0x40 || sizeHeaders > 0x100000) return FALSE;
    pi->base = base;
    pi->sizeOfImage = sizeImage;
    pi->sizeOfHeaders = sizeHeaders;
    pi->numSections = numSec;
    pi->optMagic = magic;
    {
        uint32_t ddOff = (magic == 0x20B) ? 112u : 96u;
        uint32_t numDirs = 0, cli = 0;
        memcpy(&numDirs, nt + 24 + ((magic == 0x20B) ? 108 : 92), 4);
        if (numDirs > 14 && (uint32_t)optSize >= ddOff + 15 * 8 &&
            memcpy(&cli, nt + 24 + ddOff + 14 * 8, 4), cli != 0) {
            pi->cliRva = cli;
        }
    }
    for (uint16_t i = 0; i < numSec; i++) {
        unsigned char sh[40];
        uint64_t off = base + lfanew + 24 + optSize + (uint64_t)i * 40;
        if (!ReadMem(off, sh, sizeof(sh))) return FALSE;
        memcpy(&pi->sec[i].virtSize, sh + 8, 4);
        memcpy(&pi->sec[i].va, sh + 12, 4);
        memcpy(&pi->sec[i].rawSize, sh + 16, 4);
        memcpy(&pi->sec[i].rawPtr, sh + 20, 4);
        if (pi->sec[i].rawPtr > 0x40000000u || pi->sec[i].rawSize > 0x40000000u) return FALSE;
    }
    return TRUE;
}

static BOOL DumpPe(uint64_t base, const PeInfo *pi, const char *path) {
    unsigned char *hdr = (unsigned char *)malloc(pi->sizeOfHeaders);
    uint32_t fileSize = pi->sizeOfHeaders;
    FILE *f = NULL;
    if (!hdr) return FALSE;
    if (!ReadMem(base, hdr, pi->sizeOfHeaders)) { free(hdr); return FALSE; }
    for (uint16_t i = 0; i < pi->numSections; i++) {
        uint32_t end = pi->sec[i].rawPtr + pi->sec[i].rawSize;
        if (end > fileSize && end < 0x40000000u) fileSize = end;
    }
    {
        unsigned char *img = (unsigned char *)calloc(1, fileSize);
        if (!img) { free(hdr); return FALSE; }
        memcpy(img, hdr, pi->sizeOfHeaders);
        for (uint16_t i = 0; i < pi->numSections; i++) {
            uint32_t sz = pi->sec[i].rawSize;
            uint32_t vsz = pi->sec[i].virtSize;
            if (sz == 0) continue;
            if (vsz != 0 && vsz < sz) sz = vsz;
            if (pi->sec[i].rawPtr + sz > fileSize) continue;
            if (!ReadMem(base + pi->sec[i].va, img + pi->sec[i].rawPtr, sz)) {
                /* keep going: a partially readable section is still useful */
            }
        }
        /* Some loaders (CoreCLR Assembly.Load(byte[]), mmap'd payloads) keep the
         * raw file image in memory instead of a section-aligned mapped image. Tell
         * the two apart through the CLI header: in a mapped image the metadata
         * root ("BSJB") sits at RVA(cli), in a raw image at PointerToRawData+delta. */
        if (pi->cliRva) {
            int32_t delta = -1;
            for (uint16_t i = 0; i < pi->numSections; i++) {
                uint32_t va = pi->sec[i].va, vsz = pi->sec[i].virtSize ? pi->sec[i].virtSize : pi->sec[i].rawSize;
                if (pi->cliRva >= va && pi->cliRva < va + vsz) { delta = (int32_t)(pi->sec[i].rawPtr + (pi->cliRva - va)); break; }
            }
            if (delta < 0 || (uint32_t)delta + 4 > fileSize || memcmp(img + delta, "BSJB", 4) != 0) {
                if (ReadMem(base, img, fileSize)) {
                    /* raw-image layout: whole file is contiguous at base */
                }
            }
        }
        f = fopen(path, "wb");
        if (f) { fwrite(img, 1, fileSize, f); fclose(f); }
        free(img);
    }
    free(hdr);
    return f != NULL;
}

/* ---- JSON helpers ---- */
static void JsonEsc(FILE *f, const char *s) {
    fputc('"', f);
    for (; *s; s++) {
        unsigned char c = (unsigned char)*s;
        if (c == '"' || c == '\\') { fputc('\\', f); fputc(c, f); }
        else if (c == '\n') fputs("\\n", f);
        else if (c == '\r') fputs("\\r", f);
        else if (c == '\t') fputs("\\t", f);
        else if (c < 0x20) fprintf(f, "\\u%04x", c);
        else fputc(c, f);
    }
    fputc('"', f);
}
static void JsonEscW(FILE *f, const WCHAR *w) {
    char buf[HFRO_NAME_CHARS * 4];
    WideCharToMultiByte(CP_UTF8, 0, w, -1, buf, sizeof(buf), NULL, NULL);
    JsonEsc(f, buf);
}

static const char *BaseName(const char *p) {
    const char *s = strrchr(p, '\\');
    return s ? s + 1 : p;
}

static DWORD FindPidByName(const wchar_t *name) {
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    PROCESSENTRY32W pe;
    DWORD pid = 0;
    if (snap == INVALID_HANDLE_VALUE) return 0;
    pe.dwSize = sizeof(pe);
    if (Process32FirstW(snap, &pe)) {
        do {
            if (_wcsicmp(pe.szExeFile, name) == 0) { pid = pe.th32ProcessID; break; }
        } while (Process32NextW(snap, &pe));
    }
    CloseHandle(snap);
    return pid;
}

static void Sanitize(const char *in, char *out, size_t n) {
    size_t j = 0;
    for (size_t i = 0; in[i] && j + 1 < n; i++) {
        char c = in[i];
        if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-') out[j++] = c;
        else out[j++] = '_';
    }
    out[j] = 0;
    if (j == 0) snprintf(out, n, "image");
}

typedef struct {
    int hidden;
    uint64_t base;
    uint32_t size;
    char path[HFRO_NAME_CHARS * 4];
    char dumped[HFRO_NAME_CHARS * 4];
} Entry;

int wmain(int argc, wchar_t **argv) {
    const wchar_t *cmd = argc > 1 ? argv[1] : L"help";
    int useDriver;
    if (wcscmp(cmd, L"help") == 0 || wcscmp(cmd, L"--help") == 0) {
        printf("hfrcorectl ping\n");
        printf("hfrcorectl modules --pid N | --name x.exe\n");
        printf("hfrcorectl dump --pid N | --name x.exe --out DIR [--max-mb 128] [--no-driver] [--hidden-only]\n");
        printf("hfrcorectl write --pid N | --name x.exe --addr 0xADDR --hex 90,90,C3 [--no-driver]\n");
        return 0;
    }

    useDriver = !(argc > 2 && wcscmp(argv[argc - 1], L"--no-driver") == 0);
    if (useDriver) DriverOpen();
    int haveDriver = g_dev != INVALID_HANDLE_VALUE;

    if (wcscmp(cmd, L"ping") == 0) {
        unsigned int v[2] = {0, 0};
        DWORD got = 0;
        BOOL ok = haveDriver && DriverIoctl(HFRO_IOCTL_PING, NULL, 0, v, sizeof(v), &got);
        printf("{\"driver\":%s,\"magic\":%u,\"version\":%u}\n", ok ? "true" : "false", v[0], v[1]);
        return ok ? 0 : 3;
    }

    DWORD pid = 0;
    const wchar_t *outDir = NULL;
    int maxMb = 128;
    /* hidden-only: skip the module list, dump just the images that exist only
     * in memory (Assembly.Load(byte[]), manual mappers). Framework DLLs never
     * need decompiling, so the GUI path always passes this flag. */
    int hiddenOnly = 0;
    uint64_t wrAddr = 0;
    const wchar_t *hexArg = NULL;
    for (int i = 2; i < argc; i++) {
        if (wcscmp(argv[i], L"--pid") == 0 && i + 1 < argc) pid = (DWORD)_wtoi(argv[++i]);
        else if (wcscmp(argv[i], L"--name") == 0 && i + 1 < argc) pid = FindPidByName(argv[++i]);
        else if (wcscmp(argv[i], L"--out") == 0 && i + 1 < argc) outDir = argv[++i];
        else if (wcscmp(argv[i], L"--max-mb") == 0 && i + 1 < argc) maxMb = _wtoi(argv[++i]);
        else if (wcscmp(argv[i], L"--hidden-only") == 0) hiddenOnly = 1;
        else if (wcscmp(argv[i], L"--addr") == 0 && i + 1 < argc) wrAddr = wcstoull(argv[++i], NULL, 0);
        else if (wcscmp(argv[i], L"--hex") == 0 && i + 1 < argc) hexArg = argv[++i];
    }
    if (pid == 0) { fprintf(stderr, "error: --pid or --name required\n"); return 2; }
    g_pid = pid;

    {
        DWORD access = PROCESS_QUERY_INFORMATION | PROCESS_VM_READ;
        if (wcscmp(cmd, L"write") == 0) access |= PROCESS_VM_WRITE | PROCESS_VM_OPERATION;
        g_proc = OpenProcess(access, FALSE, pid);
    }
    if (g_proc == NULL && !haveDriver) {
        fprintf(stderr, "error: OpenProcess failed (%lu) and driver is not loaded\n", GetLastError());
        return 4;
    }

    if (wcscmp(cmd, L"write") == 0) {
        unsigned char data[65536];
        size_t n = 0;
        const wchar_t *p;
        int hi, lo;
        if (wrAddr == 0 || hexArg == NULL) {
            fprintf(stderr, "error: write requires --addr and --hex\n");
            return 2;
        }
        for (p = hexArg; *p; ) {
            while (*p == L' ' || *p == L',' || *p == L'-' || *p == L':' || *p == L'\t') p++;
            if (*p == 0) break;
            hi = HexNibble(p[0]);
            lo = (hi < 0) ? -1 : HexNibble(p[1]);
            if (hi < 0 || lo < 0) {
                fprintf(stderr, "error: --hex must be pairs of hex digits (e.g. 90,90,C3)\n");
                return 2;
            }
            if (n >= sizeof(data)) {
                fprintf(stderr, "error: --hex is limited to 65536 bytes per call\n");
                return 2;
            }
            data[n++] = (unsigned char)((hi << 4) | lo);
            p += 2;
        }
        if (n == 0) {
            fprintf(stderr, "error: --hex is empty\n");
            return 2;
        }
        if (!WriteMem(wrAddr, data, n)) {
            fprintf(stderr, "error: write failed (%lu)\n", GetLastError());
            return 8;
        }
        printf("{\"ok\":true,\"pid\":%lu,\"addr\":%llu,\"size\":%zu}\n", pid, (unsigned long long)wrAddr, n);
        return 0;
    }

    if (wcscmp(cmd, L"modules") == 0) {
        if (haveDriver) {
            ULONG count = 0;
            DWORD got = 0;
            HFRO_PID_REQ req; req.Pid = pid; req.Reserved = 0;
            if (!DriverIoctl(HFRO_IOCTL_MODULE_COUNT, &req, sizeof(req), &count, sizeof(count), &got)) {
                fprintf(stderr, "error: module count ioctl failed (%lu)\n", GetLastError());
                return 5;
            }
            printf("{\"driver\":true,\"pid\":%lu,\"count\":%lu,\"modules\":[", pid, count);
            for (ULONG i = 0; i < count; i++) {
                HFRO_MODULE_RESP m;
                HFRO_MODULE_REQ mreq; mreq.Pid = pid; mreq.Index = i;
                if (!DriverIoctl(HFRO_IOCTL_MODULE_GET, &mreq, sizeof(mreq), &m, sizeof(m), &got)) continue;
                char name[HFRO_NAME_CHARS * 4] = {0}, path[HFRO_NAME_CHARS * 4] = {0};
                WideCharToMultiByte(CP_UTF8, 0, m.Name, -1, name, sizeof(name), NULL, NULL);
                WideCharToMultiByte(CP_UTF8, 0, m.Path, -1, path, sizeof(path), NULL, NULL);
                printf("%s{\"index\":%lu,\"base\":%llu,\"size\":%lu,\"name\":", i ? "," : "", i, (unsigned long long)m.Base, m.Size);
                JsonEsc(stdout, name);
                printf(",\"path\":");
                JsonEsc(stdout, path);
                printf("}");
            }
            printf("]}\n");
            return 0;
        }
        HMODULE mods[1024]; DWORD needed = 0;
        if (!EnumProcessModulesEx(g_proc, mods, sizeof(mods), &needed, LIST_MODULES_ALL)) {
            fprintf(stderr, "error: EnumProcessModulesEx failed (%lu)\n", GetLastError());
            return 5;
        }
        DWORD n = needed / sizeof(HMODULE);
        printf("{\"driver\":false,\"pid\":%lu,\"count\":%lu,\"modules\":[", pid, n);
        for (DWORD i = 0; i < n; i++) {
            wchar_t full[HFRO_NAME_CHARS];
            char name[HFRO_NAME_CHARS * 4] = {0}, path[HFRO_NAME_CHARS * 4] = {0};
            MODULEINFO mi;
            if (!GetModuleFileNameExW(g_proc, mods[i], full, HFRO_NAME_CHARS)) full[0] = 0;
            GetModuleInformation(g_proc, mods[i], &mi, sizeof(mi));
            WideCharToMultiByte(CP_UTF8, 0, full, -1, path, sizeof(path), NULL, NULL);
            strncpy(name, BaseName(path), sizeof(name) - 1);
            printf("%s{\"index\":%lu,\"base\":%llu,\"size\":%lu,\"name\":", i ? "," : "", i, (unsigned long long)(uintptr_t)mi.lpBaseOfDll, (unsigned long)mi.SizeOfImage);
            JsonEsc(stdout, name);
            printf(",\"path\":");
            JsonEsc(stdout, path);
            printf("}");
        }
        printf("]}\n");
        return 0;
    }

    if (wcscmp(cmd, L"dump") != 0 || outDir == NULL) {
        fprintf(stderr, "error: dump requires --out DIR\n");
        return 2;
    }

    CreateDirectoryW(outDir, NULL);
    wchar_t jsonPath[1024];
    _snwprintf(jsonPath, 1024, L"%s\\hfrcore-dump.json", outDir);
    FILE *jf = _wfopen(jsonPath, L"wb");
    if (!jf) { fprintf(stderr, "error: cannot write %ls\n", jsonPath); return 6; }

    Entry *entries = (Entry *)calloc(4096, sizeof(Entry));
    int nEntries = 0;
    int maxBytes = maxMb * 1024 * 1024;
    int totalBytes = 0;

    /* 1) module list (driver sees manually mapped entries that user-mode misses) */
    if (haveDriver) {
        ULONG count = 0; DWORD got = 0;
        HFRO_PID_REQ req; req.Pid = pid; req.Reserved = 0;
        if (DriverIoctl(HFRO_IOCTL_MODULE_COUNT, &req, sizeof(req), &count, sizeof(count), &got)) {
            for (ULONG i = 0; i < count && nEntries < 4096; i++) {
                HFRO_MODULE_RESP m;
                HFRO_MODULE_REQ mreq; mreq.Pid = pid; mreq.Index = i;
                if (!DriverIoctl(HFRO_IOCTL_MODULE_GET, &mreq, sizeof(mreq), &m, sizeof(m), &got)) continue;
                Entry *e = &entries[nEntries++];
                e->base = m.Base; e->size = m.Size; e->hidden = 0;
                WideCharToMultiByte(CP_UTF8, 0, m.Path, -1, e->path, sizeof(e->path), NULL, NULL);
                if (e->path[0] == 0) WideCharToMultiByte(CP_UTF8, 0, m.Name, -1, e->path, sizeof(e->path), NULL, NULL);
            }
        }
    } else {
        HMODULE mods[1024]; DWORD needed = 0;
        if (EnumProcessModulesEx(g_proc, mods, sizeof(mods), &needed, LIST_MODULES_ALL)) {
            DWORD n = needed / sizeof(HMODULE);
            for (DWORD i = 0; i < n && nEntries < 4096; i++) {
                wchar_t full[HFRO_NAME_CHARS]; MODULEINFO mi;
                Entry *e = &entries[nEntries++];
                if (!GetModuleFileNameExW(g_proc, mods[i], full, HFRO_NAME_CHARS)) full[0] = 0;
                GetModuleInformation(g_proc, mods[i], &mi, sizeof(mi));
                WideCharToMultiByte(CP_UTF8, 0, full, -1, e->path, sizeof(e->path), NULL, NULL);
                e->base = (uint64_t)(uintptr_t)mi.lpBaseOfDll;
                e->size = (uint32_t)mi.SizeOfImage;
                e->hidden = 0;
            }
        }
    }

    /* 2) private regions that contain a PE image (manual mapping / Assembly.Load(byte[])) */
    {
        MEMORY_BASIC_INFORMATION mbi;
        uint64_t addr = 0;
        int scanned = 0;
        while (addr < 0x00007FFFFFFF0000ull && scanned < 200000) {
            if (VirtualQueryEx(g_proc, (LPCVOID)(uintptr_t)addr, &mbi, sizeof(mbi)) == 0) break;
            uint64_t regionBase = (uint64_t)(uintptr_t)mbi.BaseAddress;
            uint64_t regionSize = (uint64_t)mbi.RegionSize;
            /* .NET (CoreCLR) maps Assembly.Load(byte[]) payloads as pagefile-backed
             * sections (MEM_MAPPED), while hand-rolled manual mappers use MEM_PRIVATE,
             * so accept both and de-duplicate against the module list below. */
            if (mbi.State == MEM_COMMIT && (mbi.Type == MEM_PRIVATE || mbi.Type == MEM_MAPPED) &&
                regionSize >= 0x1000 && regionSize <= 0x40000000ull) {
                unsigned char mz[2];
                if (ReadMem(regionBase, mz, 2) && mz[0] == 'M' && mz[1] == 'Z') {
                    PeInfo pi;
                    if (PeParse(regionBase, &pi)) {
                        int dup = 0;
                        for (int k = 0; k < nEntries; k++) if (entries[k].base == regionBase) { dup = 1; break; }
                        if (!dup && nEntries < 4096) {
                            Entry *e = &entries[nEntries++];
                            e->base = regionBase; e->size = pi.sizeOfImage; e->hidden = 1;
                            snprintf(e->path, sizeof(e->path), "hidden+0x%llx", (unsigned long long)regionBase);
                        }
                    }
                }
            }
            scanned++;
            if (regionSize == 0) break;
            addr = regionBase + regionSize;
        }
    }

    fprintf(jf, "{\"ok\":true,\"pid\":%lu,\"driver\":%s,\"maxMb\":%d,\"images\":[", pid, haveDriver ? "true" : "false", maxMb);
    int dumped = 0;
    for (int i = 0; i < nEntries; i++) {
        Entry *e = &entries[i];
        PeInfo pi;
        char baseName[HFRO_NAME_CHARS * 4], safe[HFRO_NAME_CHARS * 4], file[1024];
        if (e->base == 0) continue;
        if (!PeParse(e->base, &pi)) continue;
        if (hiddenOnly && !e->hidden) continue;
        if (totalBytes + (int)pi.sizeOfImage > maxBytes) continue;
        if (e->path[0]) { strncpy(baseName, BaseName(e->path), sizeof(baseName) - 1); baseName[sizeof(baseName) - 1] = 0; }
        else snprintf(baseName, sizeof(baseName), "image_%llx", (unsigned long long)e->base);
        Sanitize(baseName, safe, sizeof(safe));
        if (e->hidden) {
            char tmp[512];
            /* keep a real extension so downstream decompilers accept the file */
            snprintf(tmp, sizeof(tmp), "hidden_%llx_%s%s", (unsigned long long)e->base, safe, pi.cliRva ? ".dll" : ".bin");
            strncpy(safe, tmp, sizeof(safe) - 1);
        }
        snprintf(file, sizeof(file), "%ls\\%s", outDir, safe);
        char finalPath[1024];
        snprintf(finalPath, sizeof(finalPath), "%s", file);
        if (!DumpPe(e->base, &pi, finalPath)) continue;
        strncpy(e->dumped, finalPath, sizeof(e->dumped) - 1);
        totalBytes += pi.sizeOfImage;
        dumped++;
        fprintf(jf, "%s{\"hidden\":%s,\"base\":%llu,\"size\":%u,\"name\":", dumped > 1 ? "," : "", e->hidden ? "true" : "false", (unsigned long long)e->base, pi.sizeOfImage);
        JsonEsc(jf, baseName);
        fprintf(jf, ",\"source\":");
        JsonEsc(jf, e->path);
        fprintf(jf, ",\"file\":");
        JsonEsc(jf, finalPath);
        fprintf(jf, "}");
    }
    fprintf(jf, "],\"dumped\":%d,\"found\":%d}\n", dumped, nEntries);
    fclose(jf);
    if (g_proc) CloseHandle(g_proc);
    printf("{\"ok\":true,\"pid\":%lu,\"driver\":%s,\"found\":%d,\"dumped\":%d,\"manifest\":\"%ls\"}\n",
           pid, haveDriver ? "true" : "false", nEntries, dumped, jsonPath);
    free(entries);
    return dumped > 0 ? 0 : 7;
}
