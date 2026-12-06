"""Daily Word digest of one explicitly bound group's own messages, sent back to it.

One request per group and day: read that day's native messages, freeze a .docx,
upload it through the existing V2 queue and send it back to the same group. A day
without messages produces nothing; a frozen day is never sent twice.
"""
import argparse
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from rsi_agent.config import WECHAT_LINUX, load
from rsi_agent.wechat import environment, private_file

BEIJING = timezone(timedelta(hours=8))
CLIENT = 'rsi-group'
STATE = Path('/var/lib/rsi-agent/group-digest')
KIND_TEXT, KIND_IMAGE, KIND_STICKER, KIND_APP = 1, 3, 47, 49
MAX_MESSAGES = 2000
MAX_TEXT = 4000


def window(day):
    start = datetime(day.year, day.month, day.day, tzinfo=BEIJING)
    return int(start.timestamp()), int((start + timedelta(days=1)).timestamp())


def clean(text, sender):
    for prefix in (sender + ':\r\n', sender + ':\n'):
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    return text.lstrip('\ufeff \t\r\n')


def label(raw, kind):
    try:
        from .link_reader import shared_link
        from .media import document_name
        link = shared_link(raw)
        if link:
            title = (link['text'].splitlines() or [''])[0].strip()
            return ('[链接] ' + title + ' ' + link['url']).strip()
        if name := document_name(raw):
            return '[文件] ' + name
    except (ValueError, KeyError, TypeError):
        pass
    return {KIND_IMAGE: '[图片]', KIND_STICKER: '[表情]', KIND_APP: '[卡片消息]'}.get(kind, '[消息]')


def collect(value, members, day):
    """That day's messages from the bound group, in native order."""
    from linux_tool import native, decode
    peer, account = value['group_peer'], value['account']
    table = 'Msg_' + hashlib.md5(peer.encode()).hexdigest()
    start, end = window(day)
    with native('message/message_0.db') as (db, receipt):
        if receipt.get('consistency') != 'committed' or receipt.get('gap'):
            raise ValueError('Committed group messages required.')
        rows = db.execute('SELECT real_sender_id,local_type,message_content,create_time FROM ' + table +
            ' WHERE create_time>=? AND create_time<? AND (local_type&4294967295) IN (1,3,47,49)'
            ' ORDER BY create_time,COALESCE(sort_seq,0),local_id LIMIT ?',
            (start, end, MAX_MESSAGES + 1)).fetchall()
        names = {r[0]: r[1] for r in db.execute('SELECT rowid,user_name FROM Name2Id')}
    items = []
    for row in rows[-MAX_MESSAGES:]:
        sender = names.get(row['real_sender_id'])
        if sender not in members:
            continue
        kind = int(row['local_type']) & 0xffffffff
        if kind == KIND_TEXT:
            text = clean(decode(row['message_content']), sender)[:MAX_TEXT]
            if not text.strip():
                continue
        else:
            text = label(decode(row['message_content']), kind)
        items.append({'time': int(row['create_time']), 'name': members.get(sender) or '群成员',
                      'self': sender == account, 'text': text})
    return items


def _paragraph(runs, space_after=70):
    return '<w:p><w:pPr><w:spacing w:after="%d"/></w:pPr>%s</w:p>' % (space_after, ''.join(runs))


def _run(text, bold=False, size=21):
    props = '<w:rPr>%s<w:sz w:val="%d"/><w:szCs w:val="%d"/></w:rPr>' % (
        '<w:b/>' if bold else '', size, size)
    return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (
        props, '<w:br/>'.join(escape(text).split('\n')))


def document(name, day, items, people):
    body = [_paragraph([_run(name + ' 群聊日报', bold=True, size=36)], 120),
            _paragraph([_run('%s · 共 %d 条 · %d 人发言' % (day.isoformat(), len(items), people),
                             size=20)], 240)]
    for item in items:
        stamp = datetime.fromtimestamp(item['time'], BEIJING).strftime('%H:%M')
        who = ('星语' if item['self'] else item['name']) + '：'
        body.append(_paragraph([_run(stamp + '  ', size=19), _run(who, bold=True),
                                _run(item['text'])]))
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>%s<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"'
        ' w:header="567" w:footer="567" w:gutter="0"/></w:sectPr></w:body></w:document>'
        % ''.join(body))
    return package(xml, name, day)


def package(document_xml, name, day):
    stamp = (day.year, day.month, day.day, 0, 0, 0)
    files = {
        '[Content_Types].xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
            '</Types>',
        '_rels/.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '</Relationships>',
        'word/document.xml': document_xml,
        'docProps/core.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"'
            ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
            ' xmlns:dcterms="http://purl.org/dc/terms/"'
            ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<dc:title>%s</dc:title><dc:creator>星语</dc:creator>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">%sT00:00:00+08:00</dcterms:created>'
            '</cp:coreProperties>' % (escape(name), day.isoformat()),
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, text in files.items():
            info = zipfile.ZipInfo(path, stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, text.encode('utf-8'))
    return stream.getvalue()


def freeze(day, blob, name, state=STATE):
    """Write the day's file once; the same day keeps the same bytes."""
    state.mkdir(mode=0o700, exist_ok=True)
    target = state / ('%s-%s.docx' % (hashlib.sha256(name.encode()).hexdigest()[:8], day.isoformat()))
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest() != hashlib.sha256(blob).hexdigest():
            raise ValueError('Frozen digest differs from the same day.')
        return target
    temporary = target.with_suffix('.tmp')
    temporary.write_bytes(blob)
    os.chmod(temporary, 0o644)
    os.link(temporary, target)
    temporary.unlink()
    return target


def prepare_state():
    """The frozen digests belong to the same account that reads and sends."""
    STATE.mkdir(mode=0o700, exist_ok=True)
    if os.geteuid() == 0:
        import pwd
        account = pwd.getpwnam('wechat-gui')
        os.chown(STATE, account.pw_uid, account.pw_gid)
    os.chmod(STATE, 0o700)


def send(value, day, blob, name):
    """Upload and submit through the account's own V2 queue; return its receipt."""
    from .reply_io import advance
    from operations.cli import load_config
    from operations.public_api import PublicAPI
    root = Path(value['_runtime']) / 'operations-state'
    policy = load_config(root / 'config.json')
    api = PublicAPI(root, policy)
    try:
        peer = value['group_peer']
        digest = hashlib.sha256(blob).hexdigest()
        key = 'group-digest-' + hashlib.sha256((peer + '\0' + day.isoformat()).encode()).hexdigest()
        try:
            job = api.s.get(CLIENT, key)
        except KeyError:
            asset = api.call({'op': 'upload', 'client': CLIENT, 'name': name, 'sha256': digest,
                              'data': base64.b64encode(blob).decode()})['id']
            api.call({'op': 'submit', 'job': {'client': CLIENT, 'request_id': key, 'peer': peer,
                      'action': 'send_file', 'execution_mode': 'verified_fast',
                      'payload': {'asset': asset}}})
            job = api.s.get(CLIENT, key)
        if job['peer'] != peer or job['action'] != 'send_file':
            raise ValueError('Stored digest request changed.')
        if job['state'] in ('queued', 'confirmed') or (
                job['state'] == 'awaiting_confirmation'
                and not (job.get('preview') or {}).get('reviewRequired')):
            try:
                advance(api, job, policy)
            except BlockingIOError:
                pass
            job = api.s.get(CLIENT, key)
        result = job.get('result') or {}
        return {'key': key, 'state': job['state'],
                'sent': bool(job['state'] == 'succeeded' and result.get('state') == 'accepted'
                             and result.get('sendClicks') == 1 and result.get('serverId')),
                'serverId': result.get('serverId'), 'sendClicks': result.get('sendClicks'),
                'localId': result.get('localId'),
                'nativeFilenameMatch': result.get('nativeFilenameMatch'),
                'code': result.get('code'), 'reason': result.get('reason')}
    finally:
        api.close()


def run(installation_path, binding_path, day, dry_run=False):
    """Read, render, freeze and send one day; runs as the client's OS user."""
    installation = load(installation_path)
    if not installation['wechat']['operations_enabled']:
        raise ValueError('WeChat operations are disabled.')
    os.environ.update(environment(installation))
    sys.path.insert(0, str(WECHAT_LINUX))
    from .group_io import group_info, load_binding
    value = load_binding(binding_path, installation)
    value['_runtime'] = installation['wechat']['runtime_root']
    items = collect(value, group_info(value), day)
    if not items:
        return {'state': 'empty', 'day': day.isoformat()}
    name = value['send_scope']['name']
    people = len({item['name'] for item in items if not item['self']})
    blob = document(name, day, items, people)
    path = freeze(day, blob, name)
    digest = hashlib.sha256(blob).hexdigest()
    if dry_run:
        return {'state': 'rendered', 'day': day.isoformat(), 'messages': len(items),
                'people': people, 'sha256': digest, 'path': str(path)}
    receipt = send(value, day, blob, '%s-%s.docx' % (name.replace('/', '-'), day.isoformat()))
    return dict(receipt, day=day.isoformat(), messages=len(items), people=people,
                sha256=digest, path=str(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--group-dir', help='Bound group directory (runs the client as wechat-gui).')
    parser.add_argument('--installation')
    parser.add_argument('--binding')
    parser.add_argument('--day', help='YYYY-MM-DD; defaults to yesterday')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    day = date.fromisoformat(args.day) if args.day else date.today() - timedelta(days=1)
    if day >= date.today():
        print(json.dumps({'state': 'skipped', 'reason': 'not a finished day'}, ensure_ascii=False))
        return
    if args.installation and args.binding:
        prepare_state()
        value = run(args.installation, args.binding, day, args.dry_run)
    elif args.group_dir:
        folder = Path(args.group_dir)
        if folder.is_symlink() or not folder.is_dir():
            raise SystemExit('Private group directory required.')
        config_path = folder / 'config.json'
        if not private_file(config_path):
            raise SystemExit('Private group configuration required.')
        config = json.loads(config_path.read_text())
        if config.get('enabled') is not True or 'installation' not in config or 'binding' not in config:
            raise SystemExit('Enabled group binding required.')
        prepare_state()
        command = ['runuser', '-u', 'wechat-gui', '--', sys.executable, '-B', '-m',
                   'trigger.group_digest', '--installation', config['installation'],
                   '--binding', config['binding'], '--day', day.isoformat()]
        if args.dry_run:
            command.append('--dry-run')
        result = subprocess.run(command, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                capture_output=True, text=True, timeout=300 + 60)
        if result.returncode:
            reason = (result.stderr.strip().splitlines() or ['unknown'])[-1][:200]
            raise SystemExit(json.dumps({'state': 'error', 'reason': reason}, ensure_ascii=False))
        value = json.loads(result.stdout)
    else:
        parser.error('--group-dir or --installation/--binding required')
    print(json.dumps(value, ensure_ascii=False))
    if value.get('state') in ('error',) or (not args.dry_run and not value.get('sent')
                                            and value.get('state') != 'empty'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()

