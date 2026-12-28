"""Record one verdict from the review queue, in the same row format the model judge writes.

  python screen/review_record.py --data data --n 3 --verdict '{"same_image": "no", "confidence": 0.9, ...}'
  python screen/review_record.py --data data --n 3 --file /tmp/v3.json
  python screen/review_record.py --data data --show 3        # print the question and composite path for item 3

The verdict must be a JSON object with at least the item's answer_key and "confidence"; the rest of the keys
asked for in the prompt are expected but not enforced.
"""
import argparse, json, os, sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--n', type=int, default=0)
    ap.add_argument('--verdict', default='')
    ap.add_argument('--file', default='')
    ap.add_argument('--show', type=int, default=0)
    ap.add_argument('--judge', default='claude-code')
    a = ap.parse_args()
    Q = json.load(open(os.path.join(a.data, 'review', 'queue.json')))
    byn = {q['n']: q for q in Q}
    if a.show:
        q = byn[a.show]
        print(f"item {q['n']} ({q['kind']}): composite {q['composite']}\nanswer key: {q['answer_key']}\n\n{q['prompt']}")
        return
    if not a.n or not (a.verdict or a.file):
        sys.exit('give --n and --verdict (or --file), or --show N')
    q = byn[a.n]
    v = json.loads(open(a.file).read() if a.file else a.verdict)
    if q['answer_key'] not in v:
        sys.exit(f"verdict lacks the key '{q['answer_key']}'")
    row = {'key': q['key'], **q['summary'], 'composite': q['composite'], 'verdict': v, 'error': None, 'seconds': 0, 'judge': a.judge}
    with open(q['verdict_file'], 'a') as fh:
        fh.write(json.dumps(row) + '\n')
    print(f"recorded item {a.n} ({q['kind']}): {q['answer_key']} = {v[q['answer_key']]}")


if __name__ == '__main__':
    main()
