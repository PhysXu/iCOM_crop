/* A native Windows GUI entry point for the bundled CPython runtime. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

typedef int (__cdecl *py_main)(int, wchar_t **);

static int error(const wchar_t *text) {
    MessageBoxW(NULL, text, L"iCOM Crop", MB_OK | MB_ICONERROR);
    return 1;
}

int WINAPI wWinMain(HINSTANCE self, HINSTANCE previous, PWSTR raw, int mode) {
    static wchar_t base[32768], dll[32768], script[32768];
    DWORD n = GetModuleFileNameW(NULL, base, 32768);
    if (!n || n > 32700 || !wcsrchr(base, L'\\'))
        return error(L"Please extract iCOM Crop to a shorter path.");
    wcscpy(wcsrchr(base, L'\\') + 1, L"runtime");
    wcscat(wcscpy(dll, base), L"\\python312.dll");
    wcscat(wcscpy(script, base), L"\\start_gui.py");
    if (GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES)
        return error(L"Extract the entire ZIP, including runtime.");

    /* Resolve all private libraries from this installation, not the caller's directory. */
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    if (!AddDllDirectory(base))
        return error(L"Runtime inaccessible.");
    HMODULE python = LoadLibraryExW(dll, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR |
                                                LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    py_main run = python ? (py_main)GetProcAddress(python, "Py_Main") : NULL;
    if (!run)
        return error(L"Cannot load python312.dll. Use Windows 10 or 11 x64.");

    int argc;
    LPWSTR *args = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!args) return error(L"Bad args.");
    LPWSTR *cli = LocalAlloc(LPTR, sizeof(LPWSTR) * (argc + 6));
    if (!cli) return error(L"Low RAM");
    cli[0] = args[0];
    cli[1] = L"-I";
    cli[2] = L"-B";
    cli[3] = L"-X";
    cli[4] = L"utf8";
    cli[5] = script;
    for (int i = 1; i < argc; ++i) cli[i + 5] = args[i];
    int result = run(argc + 5, cli);
    LocalFree(cli);
    LocalFree(args);
    return result;
}
