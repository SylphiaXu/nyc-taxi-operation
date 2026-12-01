from pathlib import Path
import os
import psycopg
from psycopg.rows import dict_row
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[2]


def connect(env_file=None, *, autocommit=False):
    keys=('PGHOST','PGPORT','PGDATABASE','PGUSER','PGPASSWORD','PGSSLMODE')
    file_values=dotenv_values(env_file or ROOT/'.env')
    if env_file:
        settings={k:file_values.get(k) or os.environ.get(k) for k in keys}
    else:
        settings={k:os.environ.get(k) or file_values.get(k) for k in keys}
    if not settings.get('PGDATABASE') or not settings.get('PGUSER'):
        raise ValueError('Set PGDATABASE and PGUSER in local .env or the process environment.')
    values={k[2:].lower():v for k,v in settings.items() if v}
    if 'database' in values:values['dbname']=values.pop('database')
    conn=psycopg.connect(**values,autocommit=True,row_factory=dict_row,connect_timeout=10)
    conn.execute("SET TIME ZONE 'UTC'")
    conn.autocommit=autocommit
    return conn
