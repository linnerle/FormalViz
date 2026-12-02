"""Validation and translation for the relationally range-restricted DRC fragment."""

from copy import deepcopy

from DRC.DRCParser import DRCParser
from DRC.SQLite3 import SQLite3
from DLOG.DLOG import (
    construct_data_structure,
    generate_ra,
    ra_tree_to_string_with_semicolon,
    semantic_checks as dlog_semantic_checks,
)
from DLOG.DLOGParser import DLOGParser
from RAP.RAP import RAPParser, generateSQL


def _ordered_union(*groups):
    return list(dict.fromkeys(item for group in groups for item in group))


def _annotate(node):
    kind = node['type']
    if kind == 'predicate':
        variables = [value for value, datatype in node['args'] if datatype == 'col']
    elif kind == 'comp':
        variables = [node[side] for side in ('left', 'right')
                     if node[side + '_type'] == 'col']
    elif kind in ('and', 'or', 'implies'):
        variables = _ordered_union(_annotate(node['left']), _annotate(node['right']))
    elif kind in ('query', 'exists', 'not'):
        variables = _annotate(node['child'])
        if kind == 'exists':
            variables = [v for v in variables if v not in node['varlist']]
    else:
        raise ValueError(f"Unsupported DRC node: {kind}")
    node['free_var_list'] = _ordered_union(variables)
    return node['free_var_list']


def _prepare(tree):
    """Give each quantifier its own variables before eliminating implications."""
    if not isinstance(tree, dict) or tree.get('type') != 'query':
        raise ValueError("Expected a DRC query")
    tree = deepcopy(tree)
    counter = 0
    names = set()
    assigned = set(_annotate(tree)) | set(tree['varlist'])

    def collect(node):
        names.update(node.get('varlist', []))
        if node['type'] == 'predicate':
            names.update(v for v, t in node['args'] if t == 'col')
        elif node['type'] == 'comp':
            names.update(node[s] for s in ('left', 'right') if node[s + '_type'] == 'col')
        for key in ('child', 'left', 'right'):
            if isinstance(node.get(key), dict):
                collect(node[key])

    collect(tree)

    def negate(node):
        if node['type'] == 'not':
            return node['child']
        if node['type'] in ('and', 'or'):
            return {'type': 'or' if node['type'] == 'and' else 'and',
                    'left': negate(node['left']), 'right': negate(node['right'])}
        return {'type': 'not', 'child': node}

    def visit(node, scope):
        nonlocal counter
        kind = node['type']
        if kind == 'exists':
            bound = node['varlist']
            if len(set(bound)) != len(bound):
                raise ValueError("Duplicate bound variables in exists/forall")
            local = dict(scope)
            renamed = []
            for variable in bound:
                name = variable
                while name in assigned or (name != variable and name in names):
                    counter += 1
                    name = f"{variable}_{counter}"
                assigned.add(name)
                names.add(name)
                local[variable] = name
                renamed.append(name)
            node['varlist'] = renamed
            node['child'] = visit(node['child'], local)
        elif kind == 'predicate':
            node['args'] = [(scope.get(v, v) if t == 'col' else v, t)
                            for v, t in node['args']]
        elif kind == 'comp':
            for side in ('left', 'right'):
                if node[side + '_type'] == 'col':
                    node[side] = scope.get(node[side], node[side])
        elif kind in ('and', 'or', 'implies'):
            node['left'] = visit(node['left'], scope)
            node['right'] = visit(node['right'], scope)
            if kind == 'implies':
                node = {'type': 'or', 'left': {'type': 'not', 'child': node['left']},
                        'right': node['right']}
        elif kind in ('not', 'query'):
            node['child'] = visit(node['child'], scope)
            if kind == 'not':
                node = negate(node['child'])
        else:
            raise ValueError(f"Unsupported DRC node: {kind}")
        return node

    tree = visit(tree, {})
    _annotate(tree)
    return tree


def _check_schema(tree, db):
    variable_types = {}
    comparisons = []

    def constrain(variable, datatype):
        previous = variable_types.get(variable)
        if previous is not None and previous != datatype:
            raise ValueError(f"Type mismatch for variable {variable}")
        variable_types[variable] = datatype

    def visit(node):
        kind = node['type']
        if kind == 'predicate':
            name = node['name']
            if not name[0].isalpha():
                raise ValueError("Relation names must begin with a letter for DLOG/RAP translation")
            if not db.relationExists(name):
                raise ValueError(f"Relation {name} does not exist")
            domains = db.getDomains(name)
            if len(domains) != len(node['args']):
                raise ValueError(
                    f"Arity mismatch for relation {name}: expected {len(domains)} "
                    f"arguments in order ({', '.join(db.getAttributes(name))}), "
                    f"got {len(node['args'])}"
                )
            for (value, datatype), domain in zip(node['args'], domains):
                expected = 'str' if domain.upper() in ('VARCHAR', 'TEXT') else 'num'
                if datatype == 'col':
                    constrain(value, expected)
                elif datatype != expected:
                    raise ValueError(f"Type mismatch in relation {name}: {value!r}")
        elif kind == 'comp':
            comparisons.append(node)
        for key in ('child', 'left', 'right'):
            if isinstance(node.get(key), dict):
                visit(node[key])

    visit(tree)
    for node in comparisons:
        types = [variable_types.get(node[s]) if node[s + '_type'] == 'col'
                 else node[s + '_type'] for s in ('left', 'right')]
        if all(types) and types[0] != types[1]:
            raise ValueError("Type mismatch in comparison")


def _limited(node):
    kind = node['type']
    if kind == 'predicate':
        result = set(node['free_var_list'])
    elif kind == 'and':
        result = _limited(node['left']) | _limited(node['right'])
    elif kind == 'or':
        result = _limited(node['left']) & _limited(node['right'])
    elif kind == 'exists':
        result = _limited(node['child']) - set(node['varlist'])
    else:
        result = set()
    node['limited_var_list'] = sorted(result)
    return result


def _check_safety(node, bound):
    kind = node['type']
    available = bound | _limited(node)
    if kind == 'and':
        _check_safety(node['left'], available)
        _check_safety(node['right'], available)
    elif kind == 'or':
        if set(node['left']['free_var_list']) != set(node['right']['free_var_list']):
            raise ValueError("Safety error: formulas connected by or must have the same free variables")
        _check_safety(node['left'], bound)
        _check_safety(node['right'], bound)
    elif kind == 'exists':
        missing = set(node['varlist']) - _limited(node['child'])
        if missing:
            raise ValueError("Safety error: quantified variables must be limited by positive relations")
        _check_safety(node['child'], bound)
    elif kind == 'not':
        missing = set(node['free_var_list']) - bound
        if missing:
            raise ValueError(f"Safety error: variables in negation are not limited: {sorted(missing)}")
        if not bound:
            raise ValueError("Safety error: not must be guarded by a positive formula in a conjunction")
        _check_safety(node['child'], bound)
    elif kind == 'comp':
        missing = set(node['free_var_list']) - bound
        if missing:
            raise ValueError("Unsupported safety fragment: comparison variables must be limited "
                             f"by positive relations: {sorted(missing)}")


def _validate(tree, db):
    prepared = _prepare(tree)
    head = prepared['varlist']
    if not head or len(set(head)) != len(head):
        raise ValueError("Query must have distinct output variables")
    if set(head) != set(prepared['free_var_list']):
        raise ValueError(
            "Output variables before '|' must equal the free variables of the formula. "
            f"Output: {', '.join(head)}. "
            f"Free: {', '.join(prepared['free_var_list'])}. "
            f"Non-output free variables needing quantifiers: "
            f"{', '.join(sorted(set(prepared['free_var_list']) - set(head))) or '(none)'}. "
            f"Output variables missing from the formula: "
            f"{', '.join(sorted(set(head) - set(prepared['free_var_list']))) or '(none)'}. "
            "Keep requested output columns; quantify other variables with exists[VARS](...)."
        )
    _check_schema(prepared, db)
    _check_safety(prepared['child'], set())
    return prepared


def semantic_checks(tree, db):
    """Return OK or an explicit semantic/safety error, without executing SQL."""
    try:
        _validate(tree, db)
        _annotate(tree)
    except ValueError as error:
        return str(error)
    return "OK"


class _DLOGCompiler:
    def __init__(self, tree, db):
        self.rules = []
        self.names = {name.lower() for name in db.relations}
        self.variables = {}
        self.counter = 0
        self.tree = tree
        self.reserved_variables = {word.upper() for word in RAPParser.reserved}
        self.reserved_variables.update(('SUM', 'AVG', 'COUNT', 'MIN', 'MAX'))
        for variable in tree['varlist']:
            self.variable(variable)

    def variable(self, name):
        if name not in self.variables:
            base = name[0].upper() + name[1:] if name[0].isalpha() else 'Var' + name
            if base.upper() in self.reserved_variables:
                base += '_value'
            candidate = base
            used = {value.upper() for value in self.variables.values()}
            suffix = 1
            while candidate.upper() in used:
                candidate = f"{base}_{suffix}"
                suffix += 1
            self.variables[name] = candidate
        return self.variables[name]

    def fresh(self, prefix):
        while True:
            self.counter += 1
            name = f"{prefix}{self.counter}"
            if name not in self.names:
                self.names.add(name)
                return name

    def term(self, value, datatype):
        if datatype == 'col':
            return self.variable(value)
        if datatype == 'str':
            return "'" + value.replace("'", "''") + "'"
        return str(value)

    def atom(self, name, variables):
        return f"{name}({','.join(self.variable(v) for v in variables)})"

    def emit(self, variables, bodies, hint):
        if not variables:
            raise ValueError("DRC translation requires a positive relational guard for Boolean subformulas")
        name = self.fresh('drc_' + hint + '_')
        atom = self.atom(name, variables)
        self.rules.extend(f"{atom} :- {', '.join(body)}." for body in bodies)
        return [atom], variables

    def compile(self, node, context=None):
        kind = node['type']
        body = list(context[0]) if context else []
        variables = context[1] if context else []
        output = _ordered_union(variables, node['free_var_list'])
        if kind == 'predicate':
            args = ','.join(self.term(v, t) for v, t in node['args'])
            atom = f"{node['name'].lower()}({args})"
            return body + [atom], output
        if kind == 'comp':
            comparison = (f"{self.term(node['left'], node['left_type'])} {node['op']} "
                          f"{self.term(node['right'], node['right_type'])}")
            return body + [comparison], output
        if kind == 'and':
            conjuncts = []

            def flatten(part):
                if part['type'] == 'and':
                    flatten(part['left'])
                    flatten(part['right'])
                else:
                    conjuncts.append(part)

            flatten(node)
            # Bind relation variables before filters, regardless of textual order.
            conjuncts.sort(key=lambda part: (
                part['type'] in ('not', 'comp'), not bool(_limited(part))))
            for part in conjuncts:
                context = self.compile(part, context)
            return context
        if kind == 'exists':
            inner = self.compile(node['child'], context)
            return inner[0], output
        if kind == 'or':
            left = self.compile(node['left'], context)
            right = self.compile(node['right'], context)
            return self.emit(output, [left[0], right[0]], 'either')
        if kind == 'not':
            child = node['child']
            if child['type'] == 'predicate':
                args = ','.join(self.term(v, t) for v, t in child['args'])
                return body + [f"not {child['name'].lower()}({args})"], variables
            if child['type'] == 'comp':
                inverse = {'=': '<>', '<>': '=', '<': '>=', '<=': '>', '>': '<=', '>=': '<'}
                comparison = dict(child, op=inverse[child['op']])
                return self.compile(comparison, context)
            free = child['free_var_list']
            independent = bool(free) and set(free) <= _limited(child)
            matches = self.compile(child, None if independent else context)
            hint = child['type']
            if hint == 'exists':
                hint += '_' + '_'.join(v.lower() for v in child['varlist'])
            predicate, _ = self.emit(free if independent else variables, [matches[0]], hint)
            return body + ["not " + predicate[0]], variables
        raise ValueError(f"Unsupported DRC node: {kind}")

    def translate(self):
        result = self.compile(self.tree['child'])
        target = 'answer' if 'answer' not in self.names else self.fresh('answer_')
        head = self.atom(target, self.tree['varlist'])
        answer_rules = [f"{head} :- {', '.join(result[0])}."]
        if len(result[0]) == 1:
            prefix = result[0][0] + " :- "
            expanded = [head + " :- " + rule[len(prefix):]
                        for rule in self.rules if rule.startswith(prefix)]
            if expanded:
                answer_rules = expanded
                self.rules = [rule for rule in self.rules if not rule.startswith(prefix)]
        return '\n'.join(answer_rules + self.rules + ['$'])


def translate_to_dlog(tree, db):
    """Translate a validated query tree to nonrecursive, range-restricted DLOG."""
    return _DLOGCompiler(_validate(tree, db), db).translate()


def convert_drc_query_to_dlog(query, db_path):
    db = SQLite3()
    db.open(db_path)
    try:
        return translate_to_dlog(DRCParser().parse(query), db)
    finally:
        db.close()


def convert_drc_query_to_ra(query, db_path):
    """Use the same DLOG and RAP processors as directly entered queries."""
    db = SQLite3()
    db.open(db_path)
    try:
        dlog = translate_to_dlog(DRCParser().parse(query), db)
        rules = DLOGParser().parse(dlog)
        predicates = construct_data_structure(rules)
        status = dlog_semantic_checks(db, predicates)
        if status != "OK":
            raise ValueError(status)
        return generate_ra(rules[0][0][1], predicates, db)
    finally:
        db.close()


def process_drc_query(query, db_path):
    """Validate, translate and execute; invalid queries never reach execution."""
    tree = DRCParser().parse(query)
    db = SQLite3()
    db.open(db_path)
    try:
        dlog = translate_to_dlog(tree, db)
        rules = DLOGParser().parse(dlog)
        predicates = construct_data_structure(rules)
        status = dlog_semantic_checks(db, predicates)
        if status != "OK":
            raise ValueError(status)
        ra_tree = generate_ra(rules[0][0][1], predicates, db)
        sql = generateSQL(ra_tree, db)
        rows = db.conn.execute(sql).fetchall()
        _annotate(tree)
        return {'tree': tree, 'dlog': dlog, 'ra': ra_tree_to_string_with_semicolon(ra_tree),
                'sql': sql, 'columns': tree['varlist'], 'rows': rows}
    finally:
        db.close()
