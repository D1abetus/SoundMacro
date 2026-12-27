/* SoundMacro.exe: runs SoundMacro.pyw inside this process with the Python in the "python" folder,
 * so that Windows shows the app as SoundMacro and not as Python. */
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <shellapi.h>

typedef int (*main_fn)(int, wchar_t **);
typedef void (*home_fn)(const wchar_t *);

static int fail(const wchar_t *what)
{
    MessageBoxW(NULL, what, L"SoundMacro", MB_ICONERROR);
    return 1;
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show)
{
    static wchar_t dir[32768], home[32768], dll[32768], script[32768];
    wchar_t *args[64], **given;
    int n = 0, count = 0;
    DWORD len = GetModuleFileNameW(NULL, dir, 32000);
    (void)inst; (void)prev; (void)cmd; (void)show;

    while (len && dir[len - 1] != L'\\')
        len--;
    dir[len] = 0;
    lstrcpyW(home, dir);   lstrcatW(home, L"python");
    lstrcpyW(dll, home);   lstrcatW(dll, L"\\python312.dll");
    lstrcpyW(script, dir); lstrcatW(script, L"SoundMacro.pyw");
    if (GetFileAttributesW(dll) == INVALID_FILE_ATTRIBUTES
            || GetFileAttributesW(script) == INVALID_FILE_ATTRIBUTES)
        return fail(L"SoundMacro.exe has to stay in its own folder, next to the \"python\" folder.\n\n"
                    L"To start it from somewhere else, make a shortcut to it.");
    SetCurrentDirectoryW(dir);
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    AddDllDirectory(home);
    HMODULE py = LoadLibraryExW(dll, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    if (!py)
        return fail(L"Python could not be loaded. Extract the SoundMacro zip again.");
    home_fn set_home = (home_fn)(void *)GetProcAddress(py, "Py_SetPythonHome");
    main_fn run = (main_fn)(void *)GetProcAddress(py, "Py_Main");
    if (!set_home || !run)
        return fail(L"Python could not be started. Extract the SoundMacro zip again.");
    set_home(home);

    given = CommandLineToArgvW(GetCommandLineW(), &count);
    args[n++] = given[0];
    args[n++] = L"-I";                  /* ignore other Python installations and their settings */
    args[n++] = script;
    for (int i = 1; i < count && n < 63; i++)
        args[n++] = given[i];
    args[n] = NULL;
    return run(n, args);
}
