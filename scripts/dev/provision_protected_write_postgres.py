"""Create/remove only this invocation's disposable loopback PostgreSQL resources."""
import argparse,json,os,secrets,subprocess,sys,time
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg import sql

IMAGE='postgres:16.9-bookworm@sha256:253815cf7579ffa05e1673d92e78d37273e61be0e4414e9a1449337d7925be94'
LABEL='nsl.slice=R14-S04'
def docker(*args):return subprocess.check_output(['docker',*args],stderr=subprocess.PIPE).decode().strip()
def write(path,data,private=False):
    path.write_text(json.dumps(data,sort_keys=True)+'\n');path.chmod(0o600 if private else 0o644)
def stop(output):
    p=output/'private/resources.json';r=json.loads(p.read_bytes())
    data=json.loads(docker('inspect',r['container']))[0]
    if data['Id']!=r['container_id']or data['Config']['Labels'].get('nsl.slice')!='R14-S04' or data['Config']['Labels'].get('nsl.owner')!=r['owner']:
        raise ValueError('owned PostgreSQL identity changed')
    volume=json.loads(docker('volume','inspect',r['volume']))[0]
    if volume['Labels'].get('nsl.owner')!=r['owner']:raise ValueError('owned volume identity changed')
    docker('rm','-f',r['container']);docker('volume','rm',r['volume'])
    for n in ('container','volume'):
        query=['docker','inspect',r[n]]if n=='container'else['docker','volume','inspect',r[n]]
        assert subprocess.run(query,capture_output=True).returncode!=0
    write(output/'resource-cleanup.json',dict(status='PASS',container_removed=True,volume_removed=True,owner=r['owner']))
    for path in (output/'private').iterdir():path.unlink()
    (output/'private').rmdir()

def start(output):
    output.mkdir(parents=True,exist_ok=False);private=output/'private';private.mkdir(mode=0o700)
    owner=uuid4().hex;name='nsl-r14-s04-'+owner[:12];volume=name+'-data';password=secrets.token_hex(32)
    secret=private/'postgres-password';secret.write_text(password);secret.chmod(0o600)
    docker('volume','create','--label',LABEL,'--label','nsl.owner='+owner,volume)
    identifier=docker('run','-d','--name',name,'--label',LABEL,'--label','nsl.owner='+owner,'--publish','127.0.0.1::5432','--mount','type=volume,source='+volume+',target=/var/lib/postgresql/data','--mount','type=bind,source='+str(secret.resolve())+',target=/run/pg-password,readonly','--env','POSTGRES_PASSWORD_FILE=/run/pg-password',IMAGE)
    write(private/'resources.json',dict(container=name,container_id=identifier,volume=volume,owner=owner),True)
    try:
        data=json.loads(docker('inspect',name))[0];port=int(data['NetworkSettings']['Ports']['5432/tcp'][0]['HostPort'])
        deadline=time.monotonic()+60
        while True:
            try:
                connection=psycopg.connect(host='127.0.0.1',port=port,dbname='postgres',user='postgres',password=password,connect_timeout=1,autocommit=True);break
            except psycopg.OperationalError:
                if time.monotonic()>=deadline:raise ValueError('disposable PostgreSQL startup deadline')from None
                time.sleep(.2)
        urls={}
        with connection:
            for service in ('ae','eos','oa','wc'):
                role='nex_'+service+'_user';database='nex_'+service+'_test';credential=secrets.token_hex(32)
                connection.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(sql.Identifier(role),sql.Literal(credential)))
                connection.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(database),sql.Identifier(role)))
                urls['NEX_'+service.upper()+'_TEST_DATABASE_URL']=f'postgresql+psycopg://{role}:{credential}@127.0.0.1:{port}/{database}'
        write(private/'environment.json',urls,True)
        write(output/'environment-proof.json',dict(status='PASS',image=IMAGE,loopback_only=True,port=port,container_id=identifier,owner=owner,databases=['nex_'+s+'_test'for s in ('ae','eos','oa','wc')]))
        print(json.dumps(dict(status='PASS',configuration=str((private/'environment.json').resolve()))))
    except BaseException:
        stop(output);raise

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=('start','stop'));parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    try:(start if args.action=='start'else stop)(args.output.resolve())
    except Exception:
        print('Protected PostgreSQL resource operation failed; inspect private local state',file=sys.stderr);raise SystemExit(1)
