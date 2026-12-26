import copy, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import script_types as S
L = lambda *a: {'lines': [{'say': x} for x in a]}
bad = lambda P: {x[1] for x in S.check(P) if x[0] == 'FAIL'}
GOOD = {'type': 'cheap-saves-big', **L('This bucket saves your whole house from creepers.', 'Without it, one creeper took half my wall and my bed.', 'I rebuilt everything, block by block.', 'Same house, same spot, but now I pour water on the floor.', 'He walks up to me, he hisses, and he explodes.', 'I count every block of the house again.', 'Not even my door is gone.', 'Water in your house, or a creeper in your bed?')}
def main():
    for k, t in S.T.items(): assert sum(b[1] for b in t['beats']) == 100 and t['ending'] in ('top', 'choice', 'question', 'tip', 'rule') and len(t['shape']) >= 4 and 1 <= t['weight'] <= 5, k; assert S.skeleton(k)['lines'], k
    assert not bad(GOOD), S.check(GOOD)
    g = copy.deepcopy(GOOD); g['lines'][-1]['say'] = 'So use water.'; assert 'ending' in bad(g)
    g = copy.deepcopy(GOOD); g['lines'][0]['say'] = 'Did you know that water helps?'; assert 'hook' in bad(g)
    g = copy.deepcopy(GOOD); g['lines'][3]['say'] = 'Same house, same spot, and I pour water on the floor.'; assert 'turn' in bad(g)
    g = copy.deepcopy(GOOD); g['lines'][-1]['say'] = 'What do you guys think, water or not?'; assert 'ending' in bad(g)
    assert 'type' in bad(L('a')) and 'length' in bad({'type': 'what-if', **L('What if doors could bite?', 'But why?')})
    with tempfile.TemporaryDirectory() as d:
        json.dump([{'film': 'a', 'topic': 'x', 'type': 'power-ladder', 'state': 'posted'}, {'topic': 'y', 'type': 'too-strong', 'state': 'idea'}], open(d + '/topics.json', 'w')); json.dump([{'film': 'a', 'channel': 'TikTok', 'date': '2026-12-25', 'time': '08:00'}], open(d + '/posts.json', 'w'))
        r = S.pick(d, 12); assert r[0][1] == 'too-strong' and 'power-ladder' not in [x[1] for x in r[:6]] and r[-1][1] in ('viewer-asks', 'power-ladder'), r
        json.dump([{'topic': 'y', 'type': 'viewer-asks', 'state': 'idea', 'wish': 'Somebody, TikTok'}], open(d + '/topics.json', 'w')); assert 'viewer-asks' in [x[1] for x in S.pick(d, 6)]
    print('script types: all tests passed')
if __name__ == '__main__': main()
