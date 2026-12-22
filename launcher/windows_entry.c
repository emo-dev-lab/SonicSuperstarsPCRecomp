/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR args, int show){
  (void)instance; (void)previous; (void)args; (void)show;
  wchar_t dir[32768], python[32768], script[32768], command[65536];
  DWORD n=GetModuleFileNameW(NULL,dir,32768);
  if(!n || n>=32768) goto fail;
  wchar_t* slash=wcsrchr(dir,L'\\');
  if(!slash) goto fail;
  *slash=0;
  if(_snwprintf(python,32768,L"%ls\\python\\pythonw.exe",dir)<0 ||
     _snwprintf(script,32768,L"%ls\\launcher\\gui.py",dir)<0 ||
     _snwprintf(command,65536,L"\"%ls\" \"%ls\"",python,script)<0) goto fail;
  STARTUPINFOW si={0}; PROCESS_INFORMATION pi={0}; si.cb=sizeof si;
  if(!CreateProcessW(python,command,NULL,NULL,FALSE,0,NULL,dir,&si,&pi)) goto fail;
  CloseHandle(pi.hThread); CloseHandle(pi.hProcess); return 0;
fail:
  MessageBoxW(NULL,L"Could not start the launcher. Check that the release was extracted completely.",
              L"Sonic Superstars Recomp",MB_OK|MB_ICONERROR);
  return 1;
}
