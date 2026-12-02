# Domain Relational Calculus

1. Select a database. The schema panel lists its relations and columns.
2. Enter `{X,Y | formula}`, or click an example code block for `movies2.db`
   to insert it into the DRC field.
3. Submit the query. Syntax, schema, type, scope, and safety checks run before
   the tree, translations, or results are displayed.
4. Click a tree node to inspect its standalone result and SQL when available.
   The answer node restores the final query result. Negation and comparison
   nodes may require bindings supplied by the surrounding formula; the tool
   explains this instead of executing an unsafe standalone expression.
5. Use Previous/Next for results longer than eight rows.
6. Use **Open query in DLOGViz** above the table to open the displayed result's
   query in DLOG. Additional full-query translations and SQL are available in
   the sidebar's **Translations and SQL** section. The selected database and
   translated expression are carried to the selected view.

Original variable names such as `A` and `M` are retained in DLOG and RA.
Generated intermediate predicates have descriptive `drc_...` names.
Names are adjusted only when required by the target notation or to avoid
collisions, including case-only differences and shadowed quantifiers.

Translations are simplified for their target notation. Conjunctions and
positive existential quantifiers normally share one DLOG rule; complex
negation may still need a named intermediate predicate. RA translation combines
redundant projections/filters and moves compatible renames upward, using source
column names internally and preserving the requested output names. Necessary
renames, duplicate elimination and full-tuple negation are retained: smaller
trees must not change the answer. The original DRC formula tree is unchanged.

## Syntax

- Relation atoms: `actors(A)`, `movies(M,'Kurosawa')`.
- Connectives: `and`, `or`, `not`, and implication `->`.
- Quantifiers: `exists[M](formula)` and `forall[M](formula)`.
- Comparisons: `=`, `<>`, `<`, `<=`, `>`, `>=`.
- Strings use single quotes. Double an apostrophe inside a string:
  `'O''Brien'`. Signed numbers, zero, and decimals are accepted.
- Variables are case-sensitive; relation names and keywords are not.
- Precedence, highest first: `not`, `and`, `or`, `->`. Use parentheses
  when in doubt. Universal formulas are visualized in their equivalent
  `not exists` form.

## Supported safety fragment

Output variables must exactly match the formula's free variables.
Positive relations must bound variables used in comparisons or negation.
Disjunctions must have the same set of free variables in both branches.
Quantified variables must be positively bounded in their scope and must
not escape that scope. Equality-only bindings, such as `{X | X = 1}`,
are not supported.

An invalid submission clears previous results and translations, so they cannot
be mistaken for the rejected query's output. Changing the database also clears
the current tree and results. Reset additionally clears the DRC input.

Execution follows the RA processor's existing case-insensitive
string-selection behavior.

## Optional natural-language input

With local Ollama running, select a database, enter an English question, and
click **Generate candidate DRC with Ollama**. Only the question and database
schema are sent to the local service, not table rows. The default local model
is `gemma4:e4b`; the server's `OLLAMA_MODEL` environment variable can select
another installed local model. Cloud-backed models are rejected.

English questions may span lines or contain extra spaces and tabs. These are
normalized to single spaces before generation, so accidental formatting does
not change the model request. This does not rewrite generated DRC string
literals.

If no model/service is available, the generation button stays gray. Hover over
it for installation instructions. **Optional AI: local setup** appears with
clickable installation help and terminal commands. Once setup is complete,
click **Check setup**; the panel disappears when the configured local model is
ready. No FormalViz restart is needed. With a working model, setup is hidden
by default. You can always ignore AI and type DRC directly.

The candidate must pass the same parser, schema/type/scope and safety checks,
plus DLOG and RA translation checks. The model gets up to three attempts with
validation feedback. Invalid candidates are rejected with an error, never
inserted into the input as accepted queries. The previous DRC input is preserved
on failure; old results are cleared.

Generation does not execute the query or build its tree. Review the candidate,
then click **Submit** to run the normal validated workflow. A formally valid
candidate can still misunderstand your intent: compare it and its results with
the English request. Unsupported requests may fail rather than produce a
candidate.

Ollama must be running at `127.0.0.1:11434` with the selected model installed
(`ollama pull gemma4:e4b`, then `OLLAMA_NO_CLOUD=1 ollama serve`).
Service/model errors and 120-second request timeouts appear inline.
Manual DRC entry does not require an LLM or network service.
