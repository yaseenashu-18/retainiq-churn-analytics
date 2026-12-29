"""ReBAC (Zanzibar-style) behind existing RBAC.

Tuples object#relation@subject, computed usersets
owner > admin > analyst > viewer. PostgreSQL relation_tuples
with RLS + tombstones (schema.sql); in-memory/SQLite same logic.
OpenFGA/SpiceDB drop-in behind check() interface.
"""
ROLE_ORDER = ["viewer", "analyst", "admin", "owner"]


class ReBAC:
    def __init__(self, db=None):
        self.db = db
        self.tuples = set()

    def write(self, obj, relation, subject):
        self.tuples.add((obj, relation, subject))
        if self.db:
            self.db.write_tuple(obj, relation, subject)

    def delete(self, obj, relation, subject):
        self.tuples.discard((obj, relation, subject))
        if self.db:
            self.db.delete_tuple(obj, relation, subject)

    def check(self, subject, relation, obj, _depth=0):
        if _depth > 10:
            return False
        tuples = self.tuples
        if self.db:
            tuples = tuples | self.db.list_tuples(obj)
        if (obj, relation, subject) in tuples:
            return True
        # computed usersets: higher role implies lower
        if relation in ROLE_ORDER:
            for higher in ROLE_ORDER[ROLE_ORDER.index(relation) + 1:]:
                if (obj, higher, subject) in tuples:
                    return True
        # parent inheritance: customer -> workspace -> org
        for (o, rel, subj) in list(tuples):
            if o == obj and rel == "parent":
                if self.check(subject, relation, subj, _depth + 1):
                    return True
            if o == obj and rel == relation and subj.endswith("#member"):
                group = subj[:-len("#member")]
                if self.check(subject, "member", group, _depth + 1):
                    return True
        return False
