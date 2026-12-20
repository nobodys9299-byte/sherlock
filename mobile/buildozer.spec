[app]

title = Sherlock Finder
package.name = sherlockfinder
package.domain = org.sherlockapp

source.dir = .
source.include_exts = py,json,png,jpg,kv,atlas,txt

version = 1.0.0

requirements = python3,kivy==2.3.0,requests==2.31.0,urllib3==1.26.18,chardet==5.2.0,idna==3.6,certifi

orientation = portrait
fullscreen = 0

android.permissions = INTERNET
android.api = 33
android.minapi = 21
android.ndk = 25b
android.archs = arm64-v8a
android.allow_backup = True
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 0
