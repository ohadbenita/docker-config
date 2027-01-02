#!/usr/bin/python3
import json, re, sys, time, urllib.request as http, urllib.error, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RPC = 'http://127.0.0.1:9091/transmission/rpc'
FIELDS = ['id','hashString','name','addedDate','downloadDir','labels','percentDone','error','metadataPercentComplete']
session = ''
def rpc(method, **args):
    global session
    data = json.dumps(dict(method=method, arguments=args)).encode()
    for attempt in range(2):
        try:
            req = http.Request(RPC, data, {'X-Transmission-Session-Id':session,'Content-Type':'application/json'})
            with http.urlopen(req, timeout=10) as resp:
                result = json.load(resp)
            if result['result'] != 'success':
                raise RuntimeError(result['result'])
            return result['arguments']
        except urllib.error.HTTPError as err:
            if err.code != 409 or attempt:
                raise
            session = err.headers['X-Transmission-Session-Id']

def torrents(**args):
    return rpc('torrent-get', fields=FIELDS, **args)['torrents']

def sonarr(path, body=None):
    key = ET.parse('/opt/media/sonarr/config/config.xml').findtext('ApiKey')
    req = http.Request('http://127.0.0.1:8989/api/v3/'+path,
        None if body is None else json.dumps(body).encode(),
        {'X-Api-Key':key,'Content-Type':'application/json'})
    with http.urlopen(req,timeout=15) as resp:
        return json.load(resp)

def eligible(t):
    return (not t['labels'] and t['downloadDir'].rstrip('/') == '/downloads/complete'
        and t['percentDone'] == 1 and t['metadataPercentComplete'] == 1 and not t['error']
        and re.search(r'(?i)(?<![a-z0-9])(?:s\d{1,3}[ ._-]*e\d{1,4}|\d{1,2}x\d{2,3})(?!\d)', t['name']))

def classify(t, dry=False):
    if not eligible(t):
        return 'skip'
    parsed = sonarr('parse?'+urllib.parse.urlencode({'title':t['name']}))
    series = parsed.get('series') or {}
    if not series.get('id'):
        return 'unknown series'
    episodes = parsed.get('episodes', [])
    if not episodes:
        stamp = ROOT/('refresh-'+str(int(series['id'])))
        if not dry and (not stamp.exists() or time.time()-stamp.stat().st_mtime >= 86400):
            sonarr('command',{'name':'RefreshSeries','seriesId':series['id']})
            stamp.touch()
            print('Requested metadata refresh for series',series['id'])
        return 'missing metadata'
    if any(e.get('hasFile',True) for e in episodes):
        return 'already imported'
    if dry:
        return 'would label sonarr'
    ids = [t['hashString']]
    current = torrents(ids=ids)
    if len(current)!=1 or current[0]['name']!=t['name'] or not eligible(current[0]):
        return 'changed'
    rpc('torrent-set',ids=ids,labels=['sonarr'])
    if torrents(ids=ids)[0]['labels'] != ['sonarr']:
        raise RuntimeError('label verification failed')
    print('Labeled torrent',t['id'],'for Sonarr series',series['id'])
    return 'labeled'

def classify_movie(t, dry=False):
    if (t['labels'] or t['downloadDir'].rstrip('/') != '/downloads/complete'
            or t['percentDone'] != 1 or t['metadataPercentComplete'] != 1 or t['error']
            or eligible(t)):
        return 'skip'
    key = ET.parse('/opt/media/radarr/config/config.xml').findtext('ApiKey')
    req = http.Request('http://127.0.0.1:7878/api/v3/parse?' +
        urllib.parse.urlencode({'title': t['name']}), headers={'X-Api-Key': key})
    with http.urlopen(req, timeout=15) as response:
        parsed = json.load(response)
    movie = parsed.get('movie') or {}
    if not movie.get('id'):
        info = parsed.get('parsedMovieInfo') or {}
        title, year = info.get('movieTitle'), info.get('year')
        if not title or not year:
            return 'unknown movie'
        def api(path, body=None):
            request = http.Request('http://127.0.0.1:7878/api/v3/' + path,
                None if body is None else json.dumps(body).encode(),
                {'X-Api-Key': key, 'Content-Type': 'application/json'})
            with http.urlopen(request, timeout=30) as response:
                return json.load(response)
        found = api('movie/lookup?' + urllib.parse.urlencode({'term': title}))
        normalize = lambda value: re.sub(r'[^a-z0-9]', '', value.lower())
        matches = [m for m in found if m.get('year') == year and
            normalize(title) in {normalize(m.get('title', '')),
                                normalize(m.get('originalTitle', ''))}]
        if len(matches) != 1:
            return 'ambiguous movie'
        if dry:
            return 'would register movie and label radarr'
        catalog = api('movie')
        profiles = [m['qualityProfileId'] for m in catalog]
        profile = max(set(profiles), key=profiles.count) if profiles else api('qualityprofile')[0]['id']
        roots = api('rootfolder')
        root = next((r['path'] for r in roots if r['path'] == '/movies'), None)
        if root is None:
            return 'missing movie root'
        movie = dict(matches[0], qualityProfileId=profile, rootFolderPath=root,
                     monitored=True, minimumAvailability='released',
                     addOptions={'searchForMovie': False})
        movie = api('movie', movie)
    if movie.get('movieFileId'):
        return 'already imported'
    if dry:
        return 'would label radarr'
    ids = [t['hashString']]
    current = torrents(ids=ids)
    if (len(current) != 1 or current[0]['labels']
            or current[0]['percentDone'] != 1 or current[0]['error']
            or current[0]['name'] != t['name']):
        return 'changed'
    rpc('torrent-set', ids=ids, labels=['radarr'])
    if torrents(ids=ids)[0]['labels'] != ['radarr']:
        raise RuntimeError('label verification failed')
    print('Labeled torrent', t['id'], 'for Radarr movie', movie['id'])
    return 'labeled'

if __name__ == '__main__':
    now = int(time.time())
    start = int((ROOT/'start').read_text())
    failed = False
    for t in torrents():
        if '--test' in sys.argv:
            if t['id'] in (264,265):
                print(t['id'],classify(t,True))
                print('next episode',classify(dict(t,name=t['name'].replace('S03E01','S03E03').replace('S03E02','S03E03')),True))
            continue
        if t['addedDate'] < max(start,now-7*86400):
            continue
        try:
            classify(t)
            classify_movie(t)
        except Exception as error:
            print('Torrent',t['id'],type(error).__name__,file=sys.stderr)
            failed = True
    sys.exit(int(failed))
