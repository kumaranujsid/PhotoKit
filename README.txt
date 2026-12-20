PhotoKit - offline photo & PDF toolkit   (c) sharmadghr

FOR USERS: run PhotoKit_Setup.exe. Nothing else to download, everything works offline.

FOR THE BUILDER (makes that Setup.exe):
 A) On a Windows PC:  install Python 3.11 + Inno Setup 6, then double-click build_installer.bat
                      (add the word "ai" for the edition with AI face restoration)
 B) No Windows PC:    push this folder to a GitHub repo -> Actions -> "Build PhotoKit installer" -> Run workflow
                      -> download PhotoKit_Setup from the run's Artifacts.
 Quick testing without building:  run.bat
