"""QA 차수 v1.0.0 2차."""
from ..base import Round
from . import docs, round as round_, rows

ROUND = Round.build("v1_0_0_2", round_, docs, rows)

DOCS = ROUND.docs
ROWS = ROUND.rows
match_doc = ROUND.match_doc
rows_for = ROUND.rows_for
