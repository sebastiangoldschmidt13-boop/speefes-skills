"""Tests for topic_search.py without the web: python test_topic_search.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import topic_search as t
E = [('q1', {'id': 'a', 'title': 'A', 'view_count': 5, 'duration': 30}), ('q2', {'id': 'a', 'title': 'A', 'view_count': 5, 'duration': 30}), ('q1', {'id': 'b', 'title': 'B', 'view_count': 9000, 'duration': 50}), ('q1', {'id': 'c', 'view_count': 10**7, 'duration': 900}), ('q1', None)]
R = t.rank(E); assert [i for i, _ in R] == ['b', 'a'] and len(R[1][1]['found']) == 2 and t.rank(E, True)[0][0] == 'c'
assert [t.big(x) for x in (None, 12, 2500, 3400000)] == ['?', '12', '2K', '3.4M'] and t.plain({'events': [{'segs': [{'utf8': 'one'}, {'utf8': ' two'}]}, {}, {'segs': [{'utf8': '\n three'}]}]}) == 'one two three'
print('topic_search: all tests passed')
