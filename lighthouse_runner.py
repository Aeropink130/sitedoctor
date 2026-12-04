"""Run an explicitly requested, locally installed Lighthouse CLI without a shell."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
from extras import load_json, lighthouse


def cli_path(explicit=None):
    if explicit:
        p=Path(explicit).expanduser().resolve()
        if not p.is_file() or p.suffix.lower() not in ('.js','.mjs','.cjs'):
            raise ValueError('Specify the trusted Lighthouse CLI JavaScript entry file, not a .cmd wrapper')
        return p
    launcher=shutil.which('lighthouse') or shutil.which('lighthouse.cmd')
    candidates=[]
    if launcher:
        p=Path(launcher); candidates += [p.resolve(), p.parent/'node_modules/lighthouse/cli/index.js']
    candidates.append(Path.cwd()/'node_modules/lighthouse/cli/index.js')
    if os.environ.get('APPDATA'): candidates.append(Path(os.environ['APPDATA'])/'npm/node_modules/lighthouse/cli/index.js')
    for p in candidates:
        if p.is_file() and p.suffix.lower() in ('.js','.mjs','.cjs'): return p.resolve()
    raise ValueError('Lighthouse CLI not found. Install locally or pass --lighthouse-cli; no automatic installation.')


def run_lighthouse(data, device='mobile', timeout=120, explicit=None):
    # Browser fetches third-party assets and runs site scripts; strictly opt-in.
    node=shutil.which('node')
    if not node: raise ValueError('Node.js not found')
    cli=cli_path(explicit)
    if not data.get('final_url'): raise ValueError('Static audit did not reach a final URL')
    with tempfile.TemporaryDirectory(prefix='sitedoctor-lh-') as tmp:
        output=Path(tmp)/'report.json'
        args=[node,str(cli),data['final_url'],'--output=json',f'--output-path={output}','--quiet','--chrome-flags=--headless','--no-enable-error-reporting','--only-categories=performance']
        if device=='desktop': args.append('--preset=desktop')
        # No shell, no npx, no installation, no disabling Chrome sandbox/TLS.
        with tempfile.TemporaryFile() as log:
            proc=subprocess.Popen(args, cwd=tmp, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=(os.name!='nt'))
            try: code=proc.wait(timeout=timeout)
            except (subprocess.TimeoutExpired,KeyboardInterrupt) as exc:
                if os.name!='nt':
                    try: os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError: pass
                else: proc.kill()
                proc.wait()
                if isinstance(exc,KeyboardInterrupt): raise
                raise ValueError(f'Lighthouse exceeded {timeout} seconds; browser cleanup may need manual review on Windows') from exc
            if code!=0:
                log.seek(0,2); log.seek(max(0,log.tell()-1500)); detail=log.read(1500).decode('utf-8','replace')
                raise ValueError(f'Lighthouse exit {code}: {detail}')
        result=lighthouse(data,load_json(output))
        result.update(source='local_cli',requested_device=device)
        return result
