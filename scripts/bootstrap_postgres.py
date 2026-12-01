"""Create an isolated, loopback-only project cluster using installed PostgreSQL.

No existing server or database is altered. Credentials stay in ignored local files.
Run with --bin-dir on Windows, or with PostgreSQL executables already on PATH.
"""
import argparse
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bin-dir', type=Path)
    parser.add_argument('--port', type=int, default=55432)
    parser.add_argument('--stop', action='store_true')
    args = parser.parse_args()
    local = ROOT/'.local/postgres'
    data = local/'data'
    local.mkdir(parents=True, exist_ok=True)
    def binary(name):
        path = args.bin_dir/(name+'.exe' if os.name=='nt' else name) if args.bin_dir else shutil.which(name)
        if not path or not Path(path).is_file():
            raise SystemExit('PostgreSQL executables not found; set --bin-dir or use compose.yaml.')
        return str(path)
    options = {'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
    def run(command, **kwargs):
        # A daemon can inherit a pipe and keep communicate() waiting after pg_ctl exits.
        # Use a local file instead, and bound every command.
        output=local/'last_command.log'
        with output.open('w',encoding='utf-8') as log:
            result=subprocess.run(command,stdout=log,stderr=log,timeout=75,**options,**kwargs)
        text=output.read_text(encoding='utf-8',errors='replace').strip()
        if result.returncode:raise RuntimeError(text)
        return text
    if args.stop:
        print(run([binary('pg_ctl'),'-D',str(data),'-m','fast','-w','stop']))
        return
    env_file = ROOT/'.env'
    if env_file.exists():
        values = dict(line.split('=',1) for line in env_file.read_text().splitlines() if line and not line.startswith('#'))
        required={'PGHOST':'127.0.0.1','PGPORT':str(args.port),'PGDATABASE':'taxi_operations','PGUSER':'taxi_owner'}
        if any(values.get(k)!=v for k,v in required.items()):
            raise RuntimeError('Existing .env is not this isolated cluster; it was left unchanged.')
    else:
        if (data/'PG_VERSION').exists():
            raise RuntimeError('Cluster exists but .env is missing; recover credentials instead of resetting it.')
        values={'PGHOST':'127.0.0.1','PGPORT':str(args.port),'PGDATABASE':'taxi_operations',
                'PGUSER':'taxi_owner','PGPASSWORD':secrets.token_urlsafe(30),'PGSSLMODE':'prefer'}
        env_file.write_text('\n'.join(f'{k}={v}' for k,v in values.items())+'\n',encoding='utf-8')
        if os.name!='nt':env_file.chmod(0o600)
    status=subprocess.run([binary('pg_ctl'),'-D',str(data),'status'],capture_output=True,text=True,**options)
    if status.returncode:
        with socket.socket() as check:
            check.bind(('127.0.0.1',args.port))
        if not (data/'PG_VERSION').exists():
            pw=local/'init-password.txt'
            pw.write_text(values['PGPASSWORD'],encoding='utf-8')
            if os.name!='nt':pw.chmod(0o600)
            run([binary('initdb'),'-D',str(data),'-U','taxi_owner','--pwfile',str(pw),
                 '--auth=scram-sha-256','--encoding=UTF8','--locale=C'])
            pw.unlink()
        server_options=f"-h 127.0.0.1 -p {args.port} -c shared_buffers=128MB -c max_connections=20 -c timezone=UTC"
        print(run([binary('pg_ctl'),'-D',str(data),'-l',str(local/'server.log'),
                   '-o',server_options,'-w','-t','60','start']))
    env=os.environ.copy();env.update(values);env['PGCONNECT_TIMEOUT']='5'
    env['PGDATABASE']='postgres'
    exists=run([binary('psql'),'-X','-tAc',"SELECT 1 FROM pg_database WHERE datname='taxi_operations'"],env=env)
    if not exists:
        run([binary('psql'),'-X','-v','ON_ERROR_STOP=1','-c','CREATE DATABASE taxi_operations'],env=env)
    print(f"Project PostgreSQL ready: 127.0.0.1:{args.port}/taxi_operations")
    print('Credentials saved in the ignored local .env; no password was printed.')


if __name__=='__main__':
    main()
