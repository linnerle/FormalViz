"""Benchmark installed local models through the production DRC generator.

Run from the repository root with ``python3 -m benchmarks.ollama_drc --help``.
Only synthetic schemas/questions are sent to the loopback Ollama service.
"""

import argparse
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import random
import sqlite3
import statistics
import tempfile
import time
from unittest.mock import patch
from urllib.request import ProxyHandler, Request, build_opener

from DRC import Ollama
from DRC.DRC import process_drc_query


@dataclass(frozen=True)
class Case:
    key: str
    schema: str
    question: str
    sql: str
    in_system_prompt: bool = False


CASES = [
    Case('actors', 'movies', 'List all actor names.',
         'SELECT DISTINCT name FROM actors'),
    Case('directed_movies', 'movies', 'List titles of movies directed by Kurosawa.',
         "SELECT DISTINCT title FROM movies WHERE director='Kurosawa'"),
    Case('some', 'movies', 'Find actors who act in at least one movie directed by Kurosawa.',
         """SELECT DISTINCT a.name FROM actors a WHERE EXISTS
         (SELECT 1 FROM acts x JOIN movies m ON m.title=x.title
          WHERE x.actor=a.name AND m.director='Kurosawa')"""),
    Case('only_including_idle', 'movies',
         'Find actors who act only in movies directed by Kurosawa. Include actors who have never acted.',
         """SELECT DISTINCT a.name FROM actors a WHERE NOT EXISTS
         (SELECT 1 FROM acts x WHERE x.actor=a.name AND NOT EXISTS
          (SELECT 1 FROM movies m WHERE m.title=x.title AND m.director='Kurosawa'))""",
         in_system_prompt=True),
    Case('only_with_appearance', 'movies',
         'Find actors who have acted in at least one movie and only act in movies directed by Kurosawa.',
         """SELECT DISTINCT a.name FROM actors a WHERE EXISTS
         (SELECT 1 FROM acts x WHERE x.actor=a.name) AND NOT EXISTS
         (SELECT 1 FROM acts x WHERE x.actor=a.name AND NOT EXISTS
          (SELECT 1 FROM movies m WHERE m.title=x.title AND m.director='Kurosawa'))"""),
    Case('never_acted', 'movies', 'Find actors who have never acted in any movie.',
         """SELECT DISTINCT a.name FROM actors a WHERE NOT EXISTS
         (SELECT 1 FROM acts x WHERE x.actor=a.name)"""),
    Case('both_directors', 'movies',
         'Find actors who act in a Kurosawa movie and also in a movie directed by Other.',
         """SELECT DISTINCT a.name FROM actors a WHERE EXISTS
         (SELECT 1 FROM acts x JOIN movies m ON m.title=x.title
          WHERE x.actor=a.name AND m.director='Kurosawa') AND EXISTS
         (SELECT 1 FROM acts x JOIN movies m ON m.title=x.title
          WHERE x.actor=a.name AND m.director='Other')"""),
    Case('every_movie', 'movies',
         'Find actors who act in every movie directed by Kurosawa. If there are no such movies, return all actors.',
         """SELECT DISTINCT a.name FROM actors a WHERE NOT EXISTS
         (SELECT 1 FROM movies m WHERE m.director='Kurosawa' AND NOT EXISTS
          (SELECT 1 FROM acts x WHERE x.title=m.title AND x.actor=a.name))"""),
    Case('apostrophe', 'movies', "Find actors whose name is exactly O'Brien.",
         "SELECT DISTINCT name FROM actors WHERE name='O''Brien'"),
    Case('age_range', 'teams',
         'List names of people who are at least 18 years old and younger than 35.',
         'SELECT DISTINCT name FROM people WHERE age>=18 AND age<35'),
    Case('city_membership', 'teams', 'List names of people who belong to a team based in Berlin.',
         """SELECT DISTINCT p.name FROM people p WHERE EXISTS
         (SELECT 1 FROM memberships m JOIN teams t ON t.team=m.team
          WHERE m.person=p.name AND t.city='Berlin')"""),
    Case('every_team', 'teams',
         'List names of people who belong to every team based in Berlin. If there are no Berlin teams, return all people.',
         """SELECT DISTINCT p.name FROM people p WHERE NOT EXISTS
         (SELECT 1 FROM teams t WHERE t.city='Berlin' AND NOT EXISTS
          (SELECT 1 FROM memberships m WHERE m.person=p.name AND m.team=t.team))"""),
    Case('empty_teams', 'teams', 'List names of teams that have no members.',
         """SELECT DISTINCT t.team FROM teams t WHERE NOT EXISTS
         (SELECT 1 FROM memberships m WHERE m.team=t.team)"""),
    Case('two_columns', 'teams', 'List each adult person with their name first and age second. An adult is at least 18.',
         'SELECT DISTINCT name,age FROM people WHERE age>=18'),
]

MOVIE_FIXTURES = [
    ([('Alice',), ('Bob',), ('Carol',), ('Idle',), ("O'Brien",)],
     [('Good', 'Kurosawa'), ('Classic', 'Kurosawa'), ('Bad', 'Other')],
     [('Good', 'Alice'), ('Good', 'Bob'), ('Bad', 'Bob'), ('Bad', 'Carol'),
      ('Classic', "O'Brien")]),
    ([('Ann',), ('Bea',), ('Cyd',), ('Doe',), ('Eve',)],
     [('K1', 'Kurosawa'), ('K2', 'Kurosawa'), ('O1', 'Other')],
     [('K1', 'Ann'), ('K2', 'Ann'), ('K1', 'Bea'), ('O1', 'Bea'),
      ('O1', 'Cyd'), ('K2', 'Eve')]),
    ([('Ann',), ('Idle',)], [('OtherFilm', 'Other')], [('OtherFilm', 'Ann')]),
]

TEAM_FIXTURES = [
    ([('Alice', 17), ('Bob', 25), ('Cara', 40), ('Idle', 30), ('Edge', 35)],
     [('Red', 'Berlin'), ('Blue', 'Paris'), ('Gold', 'Berlin'), ('Empty', 'Rome')],
     [('Alice', 'Red'), ('Bob', 'Red'), ('Bob', 'Blue'), ('Cara', 'Gold')]),
    ([('Ada', 18), ('Bea', 34), ('Cyd', 16), ('Idle', 50)],
     [('One', 'Berlin'), ('Two', 'Berlin'), ('Three', 'Paris')],
     [('Ada', 'One'), ('Ada', 'Two'), ('Bea', 'One')]),
    ([('Ada', 18), ('Idle', 50)], [('One', 'Paris')], [('Ada', 'One')]),
]


def create_fixtures(directory):
    paths = {'movies': [], 'teams': []}
    for schema, fixtures in (('movies', MOVIE_FIXTURES), ('teams', TEAM_FIXTURES)):
        for index, rows in enumerate(fixtures):
            path = Path(directory) / f'{schema}-{index}.db'
            with closing(sqlite3.connect(path)) as db:
                if schema == 'movies':
                    db.executescript('CREATE TABLE actors(name TEXT);'
                                     'CREATE TABLE movies(title TEXT,director TEXT);'
                                     'CREATE TABLE acts(title TEXT,actor TEXT);')
                    tables = ('actors', 'movies', 'acts')
                else:
                    db.executescript('CREATE TABLE people(name TEXT,age INTEGER);'
                                     'CREATE TABLE teams(team TEXT,city TEXT);'
                                     'CREATE TABLE memberships(person TEXT,team TEXT);')
                    tables = ('people', 'teams', 'memberships')
                for table, values in zip(tables, rows):
                    placeholders = ','.join('?' for _ in values[0])
                    db.executemany(f'INSERT INTO {table} VALUES ({placeholders})', values)
                db.commit()
            paths[schema].append(str(path))
    return paths


def check_meaning(case, query, paths):
    """Check independent SQL oracles on unseen data as well as the prompt schema."""
    for index, path in enumerate(paths):
        actual = process_drc_query(query, path)['rows']
        with closing(sqlite3.connect(path)) as db:
            expected = db.execute(case.sql).fetchall()
        if Counter(map(tuple, actual)) != Counter(expected):
            return {'fixture': index, 'expected': expected, 'actual': actual}
    return None


def read_api(path):
    opener = build_opener(ProxyHandler({}), Ollama._NoRedirect())
    with opener.open(Request(Ollama.OLLAMA_URL + path), timeout=10) as response:
        raw = response.read(Ollama.MAX_RESPONSE_BYTES + 1)
    if len(raw) > Ollama.MAX_RESPONSE_BYTES:
        raise ValueError(f'Oversized Ollama response for {path}')
    return json.loads(raw)


def run_case(case, paths):
    calls = []
    request = Ollama._request

    def measured_request(path, payload, timeout=120):
        started = time.perf_counter()
        try:
            response = request(path, payload, timeout)
        except Ollama.OllamaGenerationError as failure:
            if path == '/api/chat':
                calls.append({'wall_seconds': time.perf_counter() - started,
                              'error': str(failure), 'options': payload['options']})
            raise
        if path == '/api/chat':
            message = response.get('message')
            calls.append({
                'wall_seconds': time.perf_counter() - started,
                'content': message.get('content') if isinstance(message, dict) else None,
                'done_reason': response.get('done_reason'),
                'options': payload['options'],
                **{key: response.get(key) for key in
                   ('total_duration', 'load_duration', 'prompt_eval_count',
                    'prompt_eval_duration', 'eval_count', 'eval_duration')},
            })
        return response

    started = time.perf_counter()
    query = None
    error = None
    try:
        with patch.object(Ollama, '_request', side_effect=measured_request):
            query = Ollama.generate_drc_candidate(case.question, paths[0])
    except (Ollama.OllamaGenerationError, ValueError, TypeError, RecursionError) as failure:
        error = str(failure)
    elapsed = time.perf_counter() - started
    mismatch = None
    status = 'rejected' if query is None else 'correct'
    if query is not None:
        try:
            mismatch = check_meaning(case, query, paths)
            if mismatch is not None:
                status = 'wrong_result'
        except (ValueError, TypeError, RecursionError, sqlite3.Error) as failure:
            status, error = 'execution_error', str(failure)
    return {
        'case': case.key, 'in_system_prompt': case.in_system_prompt,
        'status': status, 'seconds': elapsed, 'attempts': len(calls),
        'query': query, 'error': error, 'mismatch': mismatch, 'calls': calls,
    }


def summarize(runs):
    times = sorted(run['seconds'] for run in runs)
    correct = [run for run in runs if run['status'] == 'correct']
    return {
        'completed': len(runs),
        'correct': len(correct),
        'accepted': sum(run['query'] is not None for run in runs),
        'wrong_result': sum(run['status'] == 'wrong_result' for run in runs),
        'rejected': sum(run['status'] == 'rejected' for run in runs),
        'first_pass_correct': sum(run['attempts'] == 1 for run in correct),
        'median_seconds_all': statistics.median(times) if times else None,
        'p95_seconds_all': times[math.ceil(len(times) * .95) - 1] if times else None,
        'median_seconds_correct': statistics.median(run['seconds'] for run in correct) if correct else None,
        'mean_attempts': statistics.mean(run['attempts'] for run in runs) if runs else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models', nargs='+', default=[
        'gemma3:270m', 'qwen2.5-coder:0.5b', 'qwen3:0.6b',
        'qwen2.5-coder:1.5b', 'qwen3:1.7b', 'gemma4:e4b',
    ])
    parser.add_argument('--repeats', type=int, default=2)
    parser.add_argument('--max-model-seconds', type=float, default=600)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.repeats < 1 or args.max_model_seconds <= 0:
        parser.error('Repeats and model time budget must be positive.')
    tags = {model['name']: model for model in read_api('/api/tags')['models']}
    missing = [model for model in args.models if model not in tags]
    if missing:
        parser.error('Install missing models first: ' + '; '.join(f'ollama pull {model}' for model in missing))
    report = {
        'started_at': datetime.now(timezone.utc).isoformat(),
        'platform': {'os': platform.system(), 'architecture': platform.machine()},
        'ollama_version': read_api('/api/version'),
        'protocol': {
            'repeats': args.repeats, 'max_model_seconds': args.max_model_seconds,
            'max_attempts': Ollama.MAX_ATTEMPTS, 'system_prompt': Ollama.SYSTEM_PROMPT,
            'notes': [
                'Sequential, single-client, local benchmark; downloads excluded.',
                'Unmodified production generation prompt, options and validation.',
                'Independent SQL result oracles on three data fixtures per schema.',
                'Only schemas/questions are sent to the model, never fixture rows.',
                'One cold query then shuffled warm cases; nearest-rank p95 includes failures.',
                'Loaded size/VRAM are Ollama estimates, not process RSS or whole-server peak RAM.',
                'The only_including_idle case is demonstrated in the system prompt.',
                'Result agreement on finite fixtures is not proof of logical equivalence.',
            ],
        },
        'cases': [case.__dict__ for case in CASES],
        'fixtures': {'movies': MOVIE_FIXTURES, 'teams': TEAM_FIXTURES},
        'models': [],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        temporary = args.output.with_suffix(args.output.suffix + '.tmp')
        temporary.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        temporary.replace(args.output)

    save()
    with tempfile.TemporaryDirectory(prefix='formalviz-benchmark-') as directory:
        fixtures = create_fixtures(directory)
        for model in args.models:
            entry = {
                'model': model, 'disk_bytes': tags[model]['size'],
                'digest': tags[model]['digest'], 'runs': [], 'memory_samples': [],
                'budget_exhausted': False,
            }
            report['models'].append(entry)
            model_started = time.perf_counter()
            with patch.dict(os.environ, {'OLLAMA_MODEL': model}):
                Ollama._local_model()
                Ollama._request('/api/generate', {'model': model, 'keep_alive': 0})
                try:
                    for repeat in range(-1, args.repeats):
                        cases = [CASES[2]] if repeat == -1 else list(CASES)
                        random.Random(42 + repeat).shuffle(cases)
                        for case in cases:
                            if time.perf_counter() - model_started >= args.max_model_seconds:
                                entry['budget_exhausted'] = True
                                break
                            result = run_case(case, fixtures[case.schema])
                            result['repeat'] = repeat
                            result['mode'] = 'cold' if repeat == -1 else 'warm'
                            entry['runs'].append(result)
                            entry['memory_samples'].append(read_api('/api/ps')['models'])
                            entry['summary'] = summarize([run for run in entry['runs'] if run['mode'] == 'warm'])
                            save()
                            print(f"{model} {result['mode']} {case.key}: {result['status']} "
                                  f"{result['seconds']:.2f}s ({result['attempts']} attempts)", flush=True)
                        if entry['budget_exhausted']:
                            break
                finally:
                    Ollama._request('/api/generate', {'model': model, 'keep_alive': 0})
            entry['elapsed_seconds'] = time.perf_counter() - model_started
            save()
    report['completed_at'] = datetime.now(timezone.utc).isoformat()
    save()
    print(f'Results saved to {args.output}', flush=True)


if __name__ == '__main__':
    main()
