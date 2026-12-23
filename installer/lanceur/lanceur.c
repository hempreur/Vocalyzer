/* NeuralVoiceStudio.exe : lance l'application avec le Python privé du dossier.
   Aucune autre action : pas de réseau, pas de registre. */
#ifndef UNICODE
#define UNICODE
#endif
#include <windows.h>

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR args, int show) {
    static wchar_t dir[32768], cmd[32768];
    DWORD n = GetModuleFileNameW(NULL, dir, 32000);
    while (n && dir[n - 1] != L'\\') n--;
    if (!n) return 1;
    dir[n - 1] = 0;
    lstrcpyW(cmd, dir);
    lstrcatW(cmd, L"\\.venv\\Scripts\\pythonw.exe");
    if (GetFileAttributesW(cmd) == INVALID_FILE_ATTRIBUTES) {
        MessageBoxW(NULL, L"L'installation n'est pas terminée.\n\nLancez d'abord Installer.bat, dans le même dossier.",
                    L"Neural Voice Studio AI", MB_ICONINFORMATION);
        return 1;
    }
    if (lstrlenW(dir) > 30000) return 1;
    lstrcpyW(cmd, L"\"");
    lstrcatW(cmd, dir);
    lstrcatW(cmd, L"\\.venv\\Scripts\\pythonw.exe\" -m vocalyzer");
    STARTUPINFOW si = {.cb = sizeof si};
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL, L"Démarrage impossible. Relancez Installer.bat.", L"Neural Voice Studio AI", MB_ICONERROR);
        return 1;
    }
    AllowSetForegroundWindow(pi.dwProcessId);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
