import json
import unittest
from unittest.mock import patch

import roadmap


def issue(status, reason=None):
    return {"id": "synthetic", "number": 123, "labels": {"nodes": []},
            "stateReason": reason, "title": "PRIVATE",
            "projectItems": {"membership": {"more": False}, "nodes": [
                {"project": {"id": roadmap.PROJECT}, "fieldValueByName": {"name": status}}
            ]}}


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads(roadmap.CONFIG.read_text(encoding="utf-8"))

    @patch("roadmap.fetch", return_value=("OPEN", [issue("Planned")]))
    def test_only_reviewed_milestone_labels_in_order(self, fetch):
        data = roadmap.rows(self.config)
        self.assertEqual(fetch.call_count, 11)
        self.assertEqual([row[0] for row in data], list(self.config))
        self.assertNotIn("PRIVATE", str(data))
        self.assertEqual([row[1] for row in data],
                         [spec["label"] for spec in self.config.values()])

    def test_priority(self):
        for statuses, expected in [
            ([], ("Planned", None)),
            (["Planned"], ("Planned", 0)),
            (["Completed", "Completed"], ("Completed", 100)),
            (["Completed", "Planned"], ("In Progress", 50)),
            (["In Review"], ("In Progress", 0)),
            (["In Progress"], ("In Progress", 0)),
            (["Blocked", "Planned"], ("Blocked", 0)),
            (["Completed", "Blocked", "In Review"], ("Blocked", 33)),
        ]:
            with self.subTest(statuses=statuses):
                self.assertEqual(roadmap.summarize(list(map(issue, statuses))), expected)

    def test_discarded(self):
        discarded = issue("Completed", "NOT_PLANNED")
        discarded["projectItems"] = None
        self.assertEqual(roadmap.summarize([discarded]), ("Planned", None))
        self.assertEqual(roadmap.summarize([discarded, issue("Planned")]), ("Planned", 0))
        self.assertEqual(roadmap.summarize([discarded, issue("Completed")]), ("Completed", 100))

    def test_missing_status_or_project(self):
        for status in ("Unknown", None):
            with self.assertRaises(ValueError):
                roadmap.summarize([issue("Blocked"), issue(status)])
        record = issue("Completed")
        record["projectItems"]["nodes"][0]["project"]["id"] = "other"
        with self.assertRaises(ValueError):
            roadmap.summarize([record])
        record["projectItems"]["membership"]["more"] = True
        with self.assertRaises(ValueError):
            roadmap.summarize([record])

    def test_duplicates_and_temporary_issues_are_excluded_before_status_lookup(self):
        excluded = [
            issue("Completed", "DUPLICATE"),
            dict(issue("Completed"), labels={"nodes": [{"name": "Duplicate"}]}),
            dict(issue("Blocked"), title="[temp] disposable"),
            dict(issue("Completed"), number=97),
            dict(issue("Completed"), number=99),
        ]
        for item in excluded:
            item["projectItems"] = None
        self.assertEqual(roadmap.summarize(excluded), ("Planned", None))
        self.assertEqual(roadmap.summarize(excluded + [issue("Planned")]), ("Planned", 0))

    @patch("builtins.print")
    @patch("roadmap.fetch")
    def test_inconsistencies(self, fetch, log):
        fetch.side_effect = [("OPEN", [issue("Completed")]), ("CLOSED", [])] + [
            ("OPEN", [issue("Planned")])] * 9
        data = roadmap.rows(self.config)
        self.assertEqual(log.call_count, 2)
        self.assertEqual(data[0][2], "Completed")
        self.assertEqual(data[1][2], "Planned")

    @patch("roadmap.subprocess.run")
    def test_pagination_and_partial_results(self, run):
        def page(identifier, more):
            record = dict(issue("Planned"), id=identifier)
            batch = {"nodes": [record], "totalCount": 2, "pageInfo": {"hasNextPage": more}}
            return {"data": {"node": {"id": roadmap.PROJECT, "public": True},
                             "repository": {"isPrivate": False,
                                            "milestone": {"state": "OPEN", "issues": batch}}}}
        first, last = page("a", True), page("b", False)
        run.return_value.stdout = json.dumps([first, last])
        self.assertEqual(len(roadmap.fetch(1)[1]), 2)
        for pages in ([first], [first, page("a", False)], [dict(first, errors=["private"]), last]):
            run.return_value.stdout = json.dumps(pages)
            with self.assertRaises(ValueError):
                roadmap.fetch(1)
        first["data"]["node"]["public"] = False
        run.return_value.stdout = json.dumps([first, last])
        with self.assertRaises(ValueError):
            roadmap.fetch(1)
        first["data"]["node"] = None
        run.return_value.stdout = json.dumps([first, last])
        with self.assertRaises(ValueError):
            roadmap.fetch(1)


if __name__ == "__main__":
    unittest.main()
