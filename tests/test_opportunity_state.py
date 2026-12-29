"""Offline regression cases grounded in five known public GitHub issues.

Issue numbers and states were checked on 2026-11-21. Fixtures are frozen
examples, not promises that live task status remains unchanged.
"""

import unittest

from opportunity_state import (WORK_CLAIM, classify, confirmed_claim, recheck_targets,
                               related_pull_requests)

ACTOR = "tire0011"


def issue(repo, number, *, state="open", creator="someone", assignees=()):
    return {
        "html_url": f"https://github.com/{repo}/issues/{number}",
        "state": state,
        "user": {"login": creator},
        "assignees": [{"login": login} for login in assignees],
    }


def status(record, comments=(), prs=(), **kwargs):
    return classify(record, list(comments), list(prs), actor=ACTOR, **kwargs)


class HistoricalIssueRegressionTests(unittest.TestCase):
    def test_441_our_existing_comment_is_a_followup(self):
        # https://github.com/OpenEuroLLM/Taskboard/issues/441
        task = issue("OpenEuroLLM/Taskboard", 441, creator="dianaonutu",
                     assignees=("dianaonutu", "sam-laing"))
        comment = {"user": {"login": ACTOR}, "html_url":
                   "https://github.com/OpenEuroLLM/Taskboard/issues/441#issuecomment-6988821622"}
        observed = status(task, [comment])
        self.assertEqual(observed["status"], "follow_up")
        self.assertEqual(observed["reason"], "actor_commented")
        self.assertIn("6988821622", observed["evidence_urls"][0])

    def test_163_our_own_issue_is_not_new(self):
        # https://github.com/OpenEuroLLM/oellm-eval/issues/163
        observed = status(issue("OpenEuroLLM/oellm-eval", 163, creator=ACTOR))
        self.assertEqual(observed["status"], "follow_up")
        self.assertEqual(observed["reason"], "actor_created_issue")

    def test_warc_audio_8_assigned_work_is_not_claimed_free(self):
        # https://github.com/OpenEuroLLM/web-data-processing/issues/8
        task = issue("OpenEuroLLM/web-data-processing", 8, creator="nvanva",
                     assignees=("nvanva", "akutuzov", "MariaFjodorowa"))
        observed = status(task)
        self.assertEqual(observed["status"], "in_progress")
        self.assertEqual(observed["reason"], "assigned_stale")
        self.assertIsNone(observed["last_activity_at"])

    def test_evalchemy_165_is_a_new_candidate_not_a_verified_slot(self):
        # https://github.com/OpenEuroLLM/oellm-eval/issues/165
        observed = status(issue("OpenEuroLLM/oellm-eval", 165, creator="HannanJaved"))
        self.assertEqual(observed["status"], "new")
        self.assertIn("no_observed", observed["reason"])

    def test_flores_169_closed_is_not_recommended(self):
        # https://github.com/OpenEuroLLM/oellm-eval/issues/169
        observed = status(issue("OpenEuroLLM/oellm-eval", 169, state="closed",
                                creator="HannanJaved", assignees=("HannanJaved",)))
        self.assertEqual(observed["status"], "closed_or_resolved")
        self.assertIn("not_proof_of_fix", observed["reason"])


class StateSafetyTests(unittest.TestCase):
    def setUp(self):
        self.task = issue("OpenEuroLLM/oellm-eval", 165, creator="HannanJaved")
        self.pr_url = "https://github.com/OpenEuroLLM/oellm-eval/pull/300"

    def test_live_linked_pr_does_not_count_as_a_new_task(self):
        pr = {"url": self.pr_url, "state": "open", "author": "other", "merged": False}
        result = status(self.task, prs=[pr])
        self.assertEqual(result["status"], "in_progress")
        self.assertEqual(result["evidence_urls"], [self.pr_url])
        self.assertIn("not_proof_of_fix", result["reason"])

    def test_research_graph_pr_mention_is_not_work_on_judgearena_issue(self):
        target = issue("OpenEuroLLM/JudgeArena", 24, creator="kargibora")
        crossrepo_pr = {
            "url": "https://github.com/tire0011/ai-research-graph/pull/51",
            "state": "closed", "merged": True, "author": ACTOR,
        }
        result = status(target, prs=[crossrepo_pr])
        self.assertEqual(result["status"], "new")
        self.assertNotEqual(result["reason"], "actor_cross_referenced_pr")

    def test_research_graph_pr_mention_is_not_work_on_post_training_issue(self):
        target = issue("OpenEuroLLM/post-training", 35, creator="maintainer")
        crossrepo_pr = {
            "url": "https://github.com/tire0011/ai-research-graph/pull/52",
            "state": "closed", "merged": True, "author": ACTOR,
        }
        self.assertEqual(status(target, prs=[crossrepo_pr])["status"], "new")

    def test_cross_repo_open_pr_cannot_imply_work_in_progress(self):
        pr = {"url": "https://github.com/other-org/other-repo/pull/5",
              "state": "open", "author": "other", "merged": False}
        self.assertEqual(status(self.task, prs=[pr])["status"], "new")

    def test_malformed_cross_reference_is_not_ignored(self):
        pr = {"url": "https://github.com/other-org/other-repo/issues/5",
              "state": "open", "author": "other"}
        with self.assertRaisesRegex(ValueError, "Invalid linked PR evidence"):
            status(self.task, prs=[pr])

    def test_real_kyutai_wav_229_collaborator_declined_requested_fix(self):
        # https://github.com/kyutai-labs/pocket-tts/issues/229
        task = issue("kyutai-labs/pocket-tts", 229, creator="davidvk89")
        comment = {
            "user": {"login": "gabrieldemarmiesse"},
            "author_association": "COLLABORATOR",
            "body": ("Yup this was intentional, otherwise the wav format doesn't "
                     "support streaming write. I don't think we'll address it though, "
                     "if you want a good wav file with the size inside, "
                     "i encourage you to write the python code."),
            "html_url": "https://github.com/kyutai-labs/pocket-tts/issues/229#issuecomment-1",
        }
        result = status(task, comments=[comment])
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(result["reason"], "maintainer_explicitly_declined_requested_work")
        self.assertIn("issues/229", result["evidence_urls"][0])

    def test_comment_without_maintainer_authority_cannot_decline(self):
        task = issue("kyutai-labs/pocket-tts", 229, creator="davidvk89")
        text = "I don't think we'll address it."
        comment = {"user": {"login": "someone"},
                   "author_association": "NONE", "body": text}
        result = status(task, comments=[comment])
        self.assertEqual(result["status"], "new")

    def test_maintainer_just_discussing_not_a_decline(self):
        task = issue("kyutai-labs/pocket-tts", 229, creator="davidvk89")
        comment = {"user": {"login": "collaborator"},
                   "author_association": "COLLABORATOR",
                   "body": "We'll address it in the next release."}
        self.assertEqual(status(task, comments=[comment])["status"], "new")

    def test_explicit_we_wont_fix_comment_from_owner_blocks_new_work(self):
        task = issue("kyutai-labs/pocket-tts", 229, creator="davidvk89")
        comment = {"author_association": "OWNER",
                   "user": {"login": "maintainer"},
                   "body": "We won't fix this in the server."}
        self.assertEqual(status(task, comments=[comment])["status"], "needs_review")

    def test_closed_or_merged_pr_does_not_prove_issue_fixed(self):
        pr = {"url": self.pr_url, "state": "closed", "author": "other", "merged": True}
        self.assertEqual(status(self.task, prs=[pr])["status"], "needs_review")

    def test_actor_pr_is_a_followup(self):
        pr = {"url": self.pr_url, "state": "open", "author": ACTOR, "merged": False}
        self.assertEqual(status(self.task, prs=[pr])["status"], "follow_up")

    def test_failed_pr_check_is_not_silently_new(self):
        result = classify(self.task, [], None, actor=ACTOR,
                          validation_error="GitHub API 503")
        self.assertEqual(result["status"], "needs_review")

    def test_unverified_without_actor_is_not_silently_new(self):
        self.assertEqual(classify(self.task, [], None, actor=None)["status"],
                         "needs_review")

    def test_human_feedback_overrides_fresh_candidates(self):
        self.assertEqual(status(self.task, feedback_state="reviewed")["status"],
                         "follow_up")
        self.assertEqual(status(self.task, feedback_state="dismissed")["status"],
                         "dismissed")
        self.assertEqual(status(self.task, feedback_state="resolved")["status"],
                         "closed_or_resolved")

    def test_canonical_pr_cross_reference_is_checked_live(self):
        hits = []

        def fake_fetch(url):
            hits.append(url)
            if "/timeline?" in url:
                return [{"event": "cross-referenced", "source": {"issue": {
                    "pull_request": {
                        "url": "https://api.github.com/repos/OpenEuroLLM/oellm-eval/pulls/300"
                    }
                }}}]
            return {"html_url": self.pr_url, "state": "open",
                    "merged_at": None, "user": {"login": "maintainer"}}

        related = related_pull_requests(fake_fetch, self.task["html_url"])
        self.assertEqual(len(related), 1)
        self.assertEqual(related[0]["url"], self.pr_url)
        self.assertEqual(len(hits), 2)

    def test_non_pr_cross_reference_is_ignored(self):
        def fake_fetch(_):
            return [{"event": "cross-referenced",
                     "source": {"issue": {"html_url": self.task["html_url"]}}}]

        self.assertEqual(related_pull_requests(fake_fetch, self.task["html_url"]), [])

    def test_pagination_limit_fails_closed(self):
        def fake_fetch(_):
            return [{"event": "commented"}] * 100

        with self.assertRaisesRegex(ValueError, "pagination cap"):
            related_pull_requests(fake_fetch, self.task["html_url"])

    def test_invalid_pr_link_is_rejected(self):
        def fake_fetch(_):
            return [{"event": "cross-referenced", "source": {"issue": {
                "pull_request": {"url": "https://evil.example/pull/1"}
            }}}]

        with self.assertRaisesRegex(ValueError, "Invalid cross-referenced PR URL"):
            related_pull_requests(fake_fetch, self.task["html_url"])


class ClaimDetectionTests(unittest.TestCase):
    """Work claims make an issue not free, also when the issue author wrote them.

    Fixtures modelled on real comments read on 2026-12-24: pgmpy/pgmpy#3767
    (author ShivenduShivu: "Asking it to be assigned. I already have a fix and
    a test ready."), shortened copies, not the live comments.
    """

    def setUp(self):
        self.task = issue("pgmpy/pgmpy", 3767, creator="ShivenduShivu")

    def comment(self, body, login="ShivenduShivu"):
        return {"user": {"login": login}, "body": body,
                "html_url": "https://github.com/pgmpy/pgmpy/issues/3767#issuecomment-1"}

    def test_claim_phrases_are_not_free(self):
        # Includes the pgmpy#3767 author comment (login defaults to the author).
        for text, login in (("Asking it to be assigned. I already have a fix and a test ready.",
                             "ShivenduShivu"),
                            ("/take", "contributor"), ("please assign me", "contributor"),
                            ("fix and test is ready", "contributor")):
            with self.subTest(text=text):
                observed = status(self.task, [self.comment(text, login=login)])
                self.assertEqual(observed["status"], "needs_review")
                self.assertEqual(observed["reason"], "work_claim_requires_coordination")
                self.assertIn("issuecomment-1", observed["evidence_urls"][0])

    def test_announced_pull_request_is_not_free(self):
        observed = status(self.task, [self.comment("I'll open a PR for this", login="contributor")])
        self.assertEqual(observed["status"], "needs_review")
        self.assertEqual(observed["reason"], "implementation_offer_requires_coordination")

    def test_claim_in_issue_body_by_author_is_not_free(self):
        task = issue("pgmpy/pgmpy", 3768, creator="ShivenduShivu")
        task["body"] = "Asking it to be assigned. I already have a fix and a test ready."
        observed = status(task)
        self.assertEqual(observed["status"], "needs_review")
        self.assertEqual(observed["reason"], "work_claim_requires_coordination")

    def test_ordinary_question_is_still_free(self):
        observed = status(self.task, [self.comment(
            "Could you clarify whether this behavior is expected? "
            "Thanks for maintaining this project.", login="contributor")])
        self.assertEqual(observed["status"], "new")


# Real comments read on 2026-12-25, shortened copies with the claim sentences
# verbatim: Boulea7 on deepset-ai/haystack#14451 (issuecomment-8068478342) and
# Rishitha2628 on DLR-RM/stable-baselines3#2185 (issuecomment-5457186966), both
# missed by the earlier pattern list.
BOULEA7_BODY = ("I prepared a focused fix for this report. ... "
                "I will open a PR with the patch and regression test.")
RISHITHA_BODY = ("Since there hasn't been a PR for this, I'd be happy to take it. ... "
                 "Does that sound like the right direction?")


class OfferedFixClaimTests(unittest.TestCase):
    """Offered or ready fixes are work claims too; questions are not."""

    def comment(self, body, login):
        return {"user": {"login": login}, "body": body, "created_at": "2026-12-25T14:16:52Z",
                "html_url": f"https://example.org/{login}"}

    def test_real_offered_fix_comments_are_claims(self):
        cases = (
            ("deepset-ai/haystack", 14451, "Boulea7", BOULEA7_BODY,
             "implementation_offer_requires_coordination"),
            ("DLR-RM/stable-baselines3", 2185, "Rishitha2628", RISHITHA_BODY,
             "work_claim_requires_coordination"),
        )
        for repo, number, login, body, reason in cases:
            with self.subTest(login=login):
                self.assertIsNotNone(WORK_CLAIM.search(body))
                observed = status(issue(repo, number, creator="reporter"),
                                  [self.comment(body, login)])
                self.assertEqual(observed["status"], "needs_review")
                self.assertEqual(observed["reason"], reason)

    def test_offered_fix_pattern_variants_are_claims(self):
        for text in ("I have prepared a fix for this.", "I wrote a patch.", "I made a PR.",
                     "I drafted a small fix.", "I'm happy to work on this.",
                     "Happy to pick up this.", "I'd like to work on this.", "Can I take this?"):
            with self.subTest(text=text):
                self.assertIsNotNone(WORK_CLAIM.search(text))

    def test_questions_that_are_not_claims_stay_free(self):
        task = issue("DLR-RM/stable-baselines3", 2185, creator="reporter")
        negatives = (
            ("Has anyone found a fix for this?", "contributor"),
            # Real maintainer question (araffin) and co-worker maybe (LarryLiZimo),
            # both on stable-baselines3#2185; neither claims the issue.
            ("Do you have a proposed fix?", "araffin"),
            ("Maybe I'll ask one of my experienced co-worker to improve on `RaplayBuffer` "
             "and make a PR.", "LarryLiZimo"),
        )
        for body, login in negatives:
            with self.subTest(login=login):
                self.assertIsNone(WORK_CLAIM.search(body))
                self.assertEqual(status(task, [self.comment(body, login)])["status"], "new")


class ConfirmedClaimTests(unittest.TestCase):
    """#1353, modelled on deepset-ai/haystack#14518 read on 2026-12-29 (shortened)."""

    def comment(self, body, login):
        return {"user": {"login": login}, "body": body,
                "html_url": f"https://github.com/x/{login}"}

    def test_new_claim_wordings_and_confirmation_reply(self):
        for text in ("I'd like to investigate this.", "I would like to look into this.",
                     "I'll start with a reproduction.",
                     "I’ll start with an offline reproduction using a mocked payload."):
            with self.subTest(text=text):
                self.assertIsNotNone(WORK_CLAIM.search(text))
        task = issue("deepset-ai/haystack", 14518, creator="reporter")
        offer = self.comment("Hi! I’d like to investigate this. I’ll start with an offline "
                             "reproduction using a mocked failed payload.", "renish7606")
        reply = self.comment("Not being handled internally — please go ahead. "
                             "Thanks for picking this up.", "CultraWhy")
        observed = status(task, [offer, reply])
        self.assertEqual((observed["status"], observed["reason"]),
                         ("needs_review", "work_claim_confirmed"))
        for body in ("Please go ahead.", "Thanks for picking this up."):  # no offer: free
            with self.subTest(body=body):
                self.assertEqual(status(task, [self.comment(body, "CultraWhy")])["status"], "new")
        # the confirmation needs a later offer by another author
        offer = ("I'd like to investigate this.", "alice", "https://x/1")
        cases = (([offer, ("please go ahead", "bob", "https://x/2")], "https://x/2"),
                 ([("please go ahead", "bob", "https://x/2")], None),          # no offer
                 ([offer, ("please go ahead", "alice", "https://x/2")], None),  # same author
                 ([("please go ahead", "bob", "https://x/2"), offer], None))    # before offer
        for texts, expected in cases:
            with self.subTest(texts=texts):
                found = confirmed_claim(texts)
                self.assertEqual(found[1] if found else None, expected)


class RecheckTargetsTests(unittest.TestCase):
    """recheck_targets with an injected fake fetch; no network."""

    def fetch(self, url):
        def issue(repo, number, state="open", comments=0):
            return {"html_url": f"https://github.com/{repo}/issues/{number}", "state": state,
                    "body": "Report body", "comments": comments,
                    "user": {"login": "reporter"}, "created_at": "2026-12-01T00:00:00Z"}

        def pr(repo, number):
            return {"html_url": f"https://github.com/{repo}/pull/{number}", "state": "open",
                    "merged_at": None, "user": {"login": "dev"},
                    "created_at": "2026-12-20T00:00:00Z"}

        def cross(repo, number):
            return [{"event": "cross-referenced", "source": {"issue": {"pull_request": {
                "url": f"https://api.github.com/repos/{repo}/pulls/{number}"}}}}]

        routes = {
            "https://api.github.com/repos/deepset-ai/haystack/issues/14451":
                issue("deepset-ai/haystack", 14451, comments=1),
            "https://api.github.com/repos/deepset-ai/haystack/issues/14451/comments?per_page=100&page=1":
                [{"user": {"login": "Boulea7"}, "body": BOULEA7_BODY,
                  "created_at": "2026-12-25T14:16:52Z",
                  "html_url": "https://github.com/deepset-ai/haystack/issues/14451#issuecomment-8068478342"}],
            "https://api.github.com/repos/acme/free/issues/1": issue("acme/free", 1),
            "https://api.github.com/repos/acme/work/issues/2": issue("acme/work", 2),
            "https://api.github.com/repos/acme/work/pulls/7": pr("acme/work", 7),
            "https://api.github.com/repos/acme/other/issues/4": issue("acme/other", 4),
            "https://api.github.com/repos/elsewhere/project/pulls/9": pr("elsewhere/project", 9),
            "https://api.github.com/repos/acme/done/issues/3": issue("acme/done", 3, state="closed"),
            "https://api.github.com/repos/acme/partial/issues/5": issue("acme/partial", 5, comments=2),
            "https://api.github.com/repos/acme/partial/issues/5/comments?per_page=100&page=1":
                [{"user": {"login": "someone"}, "body": "hello"}],  # count mismatch
        }
        timelines = {"/issues/1/timeline?": [],
                     "/issues/2/timeline?": cross("acme/work", 7),
                     "/issues/4/timeline?": cross("elsewhere/project", 9)}
        for suffix, value in timelines.items():
            if suffix in url:
                return value
        if url in routes:
            return routes[url]
        raise AssertionError(f"unexpected fetch: {url}")

    def test_four_states(self):
        records = recheck_targets(
            ["deepset-ai/haystack#14451", "acme/free#1", "acme/work#2", "acme/done#3"],
            self.fetch)
        by_target = {r["target"]: r for r in records}
        claimed = by_target["deepset-ai/haystack#14451"]
        self.assertEqual(claimed["state"], "claimed")
        self.assertEqual((claimed["author"], claimed["date"]),
                         ("Boulea7", "2026-12-25T14:16:52Z"))
        self.assertIn("I prepared a focused fix for this report.", claimed["quote"])
        self.assertIn("issuecomment-8068478342", claimed["url"])
        self.assertEqual(by_target["acme/free#1"]["state"], "still_free")
        self.assertEqual(by_target["acme/work#2"]["state"], "linked_pr")
        self.assertEqual(by_target["acme/work#2"]["prs"][0]["url"],
                         "https://github.com/acme/work/pull/7")
        self.assertEqual(by_target["acme/done#3"]["state"], "closed")

    def test_cross_repo_pr_is_not_a_linked_pr(self):
        self.assertEqual(recheck_targets(["acme/other#4"], self.fetch)[0]["state"], "still_free")

    def test_invalid_target_raises(self):
        with self.assertRaisesRegex(ValueError, "Invalid proposal target"):
            recheck_targets(["not-a-target"], self.fetch)

    def test_partial_comment_listing_raises_not_still_free(self):
        with self.assertRaisesRegex(ValueError, "Incomplete target comment fetch"):
            recheck_targets(["acme/partial#5"], self.fetch)


if __name__ == "__main__":
    unittest.main()
