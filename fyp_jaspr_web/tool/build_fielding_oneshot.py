import subprocess,pathlib
p=pathlib.Path('../backend/var/stage5_ar_20261203/fielding_oneshot_build.log')
with p.open('w',encoding='utf-8') as log:
 r=subprocess.run([r'C:\src\flutter\bin\cache\dart-sdk\bin\dart.exe','run','build_runner','build','--release','--output=web:build/jaspr','--define=build_web_compilers:entrypoint=compiler=dart2js','--define=build_web_compilers:entrypoint=dart2js_args=["-Djaspr.flags.release=true","-O2"]'],stdout=log,stderr=subprocess.STDOUT)
 print('build_exit',r.returncode)
