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
        return error(L"请先解压整个 ZIP，并将 runtime 文件夹与 iCOM Crop.exe 放在一起。");

    /* Resolve all private libraries from this installation, not the caller's directory. */
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    if (!AddDllDirectory(base))
        return error(L"无法读取内置运行库。请检查解压目录及其权限。");
    HMODULE python = LoadLibraryExW(dll, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR |
                                                LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    py_main run = python ? (py_main)GetProcAddress(python, "Py_Main") : NULL;
    if (!run)
        return error(L"无法载入 runtime\\python312.dll。请在 Windows 10 或 11 的 64 位系统上完整解压。");

    int argc;
    LPWSTR *args = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!args) return error(L"无法读取启动参数。");
    LPWSTR *cli = LocalAlloc(LPTR, sizeof(LPWSTR) * (argc + 6));
    if (!cli) return error(L"可用内存不足。");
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
