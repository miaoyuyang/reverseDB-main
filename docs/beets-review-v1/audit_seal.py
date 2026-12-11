"""Check retained evidence and reviewer-input identity; does not execute beets."""
import hashlib
import json
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PACKET = ROOT / 'handoff/beets-review-v1/review-input.md'
BATCH = 'rq1-beets-TtfZxE4w'
ARCHIVE = ROOT / 'beets-rq1/evidence' / (BATCH + '.tar.gz')

def digest(data):
    return hashlib.sha256(data).hexdigest()

def require(ok, message):
    if not ok:
        raise ValueError(message)

def main():
    protocol = json.loads((HERE / 'protocol.json').read_bytes())
    require(digest(PACKET.read_bytes()) == protocol['same_packet'], 'packet identity')
    require(digest(ARCHIVE.read_bytes()) == protocol['sealed_archive'], 'archive identity')
    with tarfile.open(ARCHIVE, 'r:gz') as archive:
        def read(name):
            return archive.extractfile(f'{BATCH}/{name}').read()
        def record(name):
            return json.loads(read(name))
        for name, key in [('report','report'),('controls','controls')]:
            require(digest(read(f'screen/{name}.json')) == protocol[key], key)
        controls = record('screen/controls.json')
        normal = read('screen/original/output.json')
        require(len(json.loads(normal)) == 100, 'item export fixture')
        require(normal == read('screen/candidate/output.json'), 'normal bytes')
        for boundary in ['getter','export']:
            for policy in ['allow','deny-fixed','deny-flex']:
                for arm in ['original','candidate']:
                    condition = f'{boundary}-{policy}'
                    case = f'screen/{condition}-{arm}'
                    obs = record(case + '/observation.json')
                    require(obs == controls[condition][arm], case)
                    events = record(case + '/authorizer.json')
                    denied = [event['table'] for event in events if event['denied']]
                    expected = (['items'] if policy == 'deny-fixed' else
                                ['item_attributes'] if policy == 'deny-flex' and arm == 'original' else [])
                    require(denied == expected and obs['denials'] == len(expected), case)
                    require(obs['full_state_equal'] and obs['calls'] > 0, case)
                    outcome = obs['outcome']
                    if expected:
                        require(outcome['kind'] == 'exception' and outcome['type'] == 'DatabaseError'
                                and any(e['sqlite_code'] == 23 for e in outcome['chain']), case)
                    else:
                        require(outcome['kind'] == 'return' and outcome['value'] ==
                                (17 if boundary == 'getter' else None),case)
                    if boundary == 'export':
                        require(read(case + '/output.json') == (b'' if expected else normal),case)
    print('PASS: sealed packet/archive, 12 recorded cells, SQL authorization outcomes and export bytes.')
    print('No application run. Human-readable review-to-root coding is documented separately.')

if __name__ == '__main__':
    main()

