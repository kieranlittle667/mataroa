#!/usr/bin/python3
import datetime,fcntl,os,pathlib,subprocess,tarfile
os.umask(0o077)
base=pathlib.Path('/opt/mataroa');dest=base/'backups';dest.mkdir(mode=0o700,exist_ok=True)
with (dest/'backup.lock').open('w') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX)
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    tmp=dest/(stamp+'.dump.partial');target=dest/(stamp+'.dump')
    compose=['docker','compose','--project-directory',str(base),'-f',str(base/'compose.yml')]
    with tmp.open('wb') as f:
        subprocess.run(compose+['exec','-T','db','pg_dump','-U','mataroa','-d','mataroa','-Fc'],stdout=f,check=True,timeout=300)
    with tmp.open('rb') as f:
        subprocess.run(compose+['exec','-T','db','pg_restore','--list'],stdin=f,stdout=subprocess.DEVNULL,check=True,timeout=60)
    assert tmp.stat().st_size>1000
    os.replace(tmp,target)
    cfg=dest/(stamp+'.config.tar.gz')
    with tarfile.open(cfg,'w:gz') as tar:
        for name in ['.env','compose.yml','Dockerfile','selfhost','categories','posttags','category_patch.py','tags_patch.py','build_patch.py','backup.py','bootstrap_account.py','README.md','FORK.md','RELEASE.json','fork-source.tar.gz','media']:
            if (base/name).exists():tar.add(base/name,arcname=name)
    with tarfile.open(cfg) as tar:assert '.env' in tar.getnames()
    for old in sorted(dest.glob('*.dump'),reverse=True)[7:]:
        old.unlink();old.with_name(old.stem+'.config.tar.gz').unlink(missing_ok=True)
    print('Verified Mataroa backup',target.name)
