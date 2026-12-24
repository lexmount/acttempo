#!/bin/bash
# Run from the private Linux host directory containing v21.
set -euo pipefail
umask 077
test "$(docker context show)" = rootless
mkdir -p gitlab
cd gitlab
name=livestage21-gitlab
host=gitlab.127.0.0.1.nip.io
if ! docker network inspect livestage21-lab >/dev/null 2>&1;then
 docker network create --internal livestage21-lab
fi
if ! docker container inspect "$name" >/dev/null 2>&1;then
 docker run -d --name "$name" --hostname "$host" --network livestage21-lab --network-alias "$host" \
 --cpus 4 --memory 10g --shm-size 256m -p 127.0.0.1:38921:38921 -p 127.0.0.1:38922:38922 \
 -e GITLAB_OMNIBUS_CONFIG="external_url 'http://$host:38921'
pages_external_url 'http://pages.127.0.0.1.nip.io:38922'
gitlab_pages['enable'] = true
gitlab_pages['inplace_chroot'] = false
gitlab_rails['gitlab_signup_enabled'] = false
letsencrypt['enable'] = false
prometheus_monitoring['enable'] = false
puma['worker_processes'] = 2
sidekiq['concurrency'] = 8" gitlab/gitlab-ce:18.7.0-ce.0
fi
if ! docker inspect "$name" --format '{{json .NetworkSettings.Networks}}' | grep -q '"bridge"'; then
 docker network connect bridge "$name"
fi
docker start "$name" >/dev/null
for i in $(seq 1 100);do
 if docker exec "$name" curl -fs --max-time 5 http://127.0.0.1:38921/-/readiness >/dev/null;then break;fi
 test "$(docker inspect "$name" --format '{{.State.Running}}')" = true || exit 2
 sleep 8
done
docker exec "$name" curl -fs --max-time 5 http://127.0.0.1:38921/-/readiness >/dev/null
if ! test -s token; then
 docker exec livestage21-gitlab gitlab-rails runner '
  user = User.find_by_username("root")
  token = user.personal_access_tokens.create!(name: "osworld-fixture", scopes: [:api], expires_at: 7.days.from_now)
  puts token.token
 ' >token.tmp
 grep -q '^glpat-' token.tmp
 mv token.tmp token
fi
python3 - <<'PY'
from pathlib import Path
import os,subprocess,json,urllib.request,urllib.parse
os.umask(0o077)
url='http://gitlab.127.0.0.1.nip.io:38921'
def api(path,data=None):
 req=urllib.request.Request(url+'/api/v4/'+path,data=urllib.parse.urlencode(data).encode() if data else None,headers={'PRIVATE-TOKEN':Path('token').read_text().strip()})
 with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)
if not api('user')['is_admin']: raise RuntimeError('Fixture admin required')
if not Path('runner-token').exists():
 d=api('user/runners',dict(runner_type='instance_type',description='OSWorld isolated GitLab Pages',run_untagged='true'))
 Path('runner-token').write_text(d['token'])
token=Path('runner-token').read_text().strip()
name='livestage21-pages'
if subprocess.call(['docker','inspect',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL):
 subprocess.run(['docker','create','--network','livestage21-lab','--name',name,'--memory','1g','--cpus','1','--pids-limit','256','gitlab/gitlab-runner:alpine-v18.7.0'],check=True)
 Path('config.toml').write_text(f'''concurrent = 1
[[runners]]
 name = "OSWorld isolated GitLab Pages"
 url = "{url}"
 token = "{token}"
 executor = "shell"
 shell = "bash"
''')
 subprocess.run(['docker','cp','config.toml',name+':/etc/gitlab-runner/config.toml'],check=True)
subprocess.run(['docker','start',name],check=True)
print([(r['status'],r['online']) for r in api('runners/all')])
PY
