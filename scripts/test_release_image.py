"""M5.2 发布条件与回拉校验。外部 GitHub 和 Docker 调用全部隔离。"""

import json
import os
import subprocess
import sys
import tomllib
import unittest
from io import BytesIO
from unittest.mock import call, patch
from urllib.error import HTTPError

import check_image
import release_image as release

SHA = "a" * 40
IMAGE_ID = "sha256:" + "b" * 64
DIGEST = "sha256:" + "c" * 64
REPOSITORY = "demo/my-agent"
VERSION = (
    "v" + tomllib.loads((release.ROOT / "backend/pyproject.toml").read_text())["project"]["version"]
)


class ReleaseTests(unittest.TestCase):
    """模拟已通过主干检查的提交，逐项破坏发布前提。"""

    def setUp(self):
        self.candidate = release.Release(VERSION, SHA, REPOSITORY, "linux/amd64")
        self.report = self.enterContext(patch.object(release, "report"))
        self.run_info = {
            "id": 123,
            "head_branch": "main",
            "event": "push",
            "head_sha": SHA,
            "status": "completed",
            "conclusion": "success",
        }
        self.context = {
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_SHA": SHA,
            "GITHUB_REPOSITORY": REPOSITORY,
        }
        environment = patch.dict(os.environ, self.context, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def test_version_and_tags(self):
        self.assertEqual(self.candidate.tags, (f"sha-{SHA}", VERSION))
        self.assertEqual(self.candidate.image, "ghcr.io/demo/my-agent-private")
        for version in ["latest", VERSION[1:], VERSION + "\n", "v9999.0.0", VERSION + ";id"]:
            with self.subTest(version=version), self.assertRaises(ValueError):
                release.Release(version, SHA, REPOSITORY, "linux/amd64")

    def test_reject_invalid_inputs_before_docker(self):
        for sha, repo, platform in [
            ("abc", REPOSITORY, "linux/amd64"),
            (SHA, "../outside", "linux/amd64"),
            (SHA, REPOSITORY, "linux/386"),
        ]:
            with self.subTest(repo=repo, sha=sha, platform=platform), self.assertRaises(ValueError):
                release.Release(VERSION, sha, repo, platform)

    def test_only_successful_main_push_for_exact_sha_passes(self):
        self.candidate.check_ci([self.run_info])
        for change in [
            {"head_sha": "d" * 40},
            {"event": "pull_request"},
            {"head_branch": "feature"},
            {"conclusion": "failure"},
            {"status": "in_progress"},
        ]:
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                self.candidate.check_ci([{**self.run_info, **change}, self.run_info])
        with self.assertRaises(RuntimeError):
            self.candidate.check_ci([])

    def test_non_main_or_non_manual_cannot_publish(self):
        for change in [
            {"GITHUB_REF": "refs/heads/other"},
            {"GITHUB_EVENT_NAME": "push"},
            {"GITHUB_SHA": "d" * 40},
            {"GITHUB_REPOSITORY": "other/repo"},
        ]:
            with patch.dict(os.environ, change), self.assertRaises(RuntimeError):
                self.candidate.check_context()

    def test_local_labels_and_architecture_must_match(self):
        data = {
            "Id": IMAGE_ID,
            "Os": "linux",
            "Architecture": "amd64",
            "Config": {"Labels": self.candidate.labels},
        }
        with patch.object(release, "docker", return_value=json.dumps([data])):
            self.assertEqual(self.candidate.inspect("local"), IMAGE_ID)
        for changed in [
            {"Architecture": "arm64"},
            {
                "Config": {
                    "Labels": {
                        **self.candidate.labels,
                        "org.opencontainers.image.revision": "local",
                    }
                }
            },
        ]:
            with (
                patch.object(release, "docker", return_value=json.dumps([{**data, **changed}])),
                self.assertRaises(RuntimeError),
            ):
                self.candidate.inspect("local")

    def test_dry_run_builds_once_and_never_pushes(self):
        with (
            patch.object(release, "docker") as docker,
            patch.object(release.Release, "inspect", return_value=IMAGE_ID),
            patch.object(release.Release, "smoke") as smoke,
        ):
            self.assertEqual(self.candidate.build(), IMAGE_ID)
            docker.assert_called_once()
            self.assertEqual(docker.call_args.args[:2], ("buildx", "build"))
            smoke.assert_called_once_with(self.candidate.local)

    def test_health_version_must_match_release(self):
        health = {"status": "ok", "version": "0.1.0"}
        check_image.check_health(health, None)
        check_image.check_health(health, "0.1.0")
        with self.assertRaisesRegex(RuntimeError, "版本"):
            check_image.check_health(health, "0.2.0")

    def test_visibility_probe_rejects_public_and_unknown_errors(self):
        with (
            patch.object(release, "urlopen", return_value=BytesIO(b'{"visibility":"public"}')),
            self.assertRaisesRegex(RuntimeError, "公开"),
        ):
            self.candidate.check_visibility("test-token")
        for status in [403, 404, 500]:
            failure = HTTPError("https://api.github.com/", status, "error", {}, None)
            with patch.object(release, "urlopen", side_effect=failure):
                with self.assertRaises(HTTPError):
                    self.candidate.check_visibility("test-token")

    def test_missing_package_blocks_real_push(self):
        failure = HTTPError("https://api.github.com/", 404, "missing", {}, None)
        with (
            patch.object(release, "urlopen", side_effect=failure),
            patch.object(release.Release, "inspect", return_value=IMAGE_ID),
            patch.object(release, "docker") as docker,
            self.assertRaises(HTTPError),
        ):
            self.publish()
        docker.assert_not_called()

    def test_anonymous_access_blocks_real_push(self):
        for response in [BytesIO(b'{"token":"anon"}'), HTTPError("url", 500, "", {}, None)]:
            with (
                patch.object(release.Release, "check_visibility"),
                patch.object(release.Release, "inspect", return_value=IMAGE_ID),
                patch.object(release, "remote_digest", return_value=DIGEST),
                patch.object(release, "urlopen", side_effect=[response, BytesIO(b"{}")]) as get,
                patch.object(release, "docker") as docker,
                self.assertRaises((RuntimeError, HTTPError)),
            ):
                self.publish()
            docker.assert_not_called()
            self.assertIsNone(get.call_args_list[0].args[0].get_header("Authorization"))

    def test_private_requires_authenticated_marker(self):
        with (
            patch.object(release.Release, "check_visibility"),
            patch.object(release, "remote_digest", return_value=None),
            self.assertRaisesRegex(RuntimeError, "占位"),
        ):
            self.candidate.check_private("test-token")

    def test_initialize_pushes_only_scratch_then_verifies(self):
        missing = HTTPError("url", 404, "", {}, None)
        denied = HTTPError("url", 403, "", {}, None)
        with (
            patch.object(
                release,
                "urlopen",
                side_effect=[missing, BytesIO(b'{"visibility":"private"}'), denied],
            ),
            patch.object(release, "remote_digest", return_value=DIGEST) as inspect,
            patch.object(subprocess, "run") as run,
        ):
            self.candidate.initialize("test-token")
        run.assert_called_once()
        args, kwargs = run.call_args
        self.assertEqual(args[0][-1], "-")
        self.assertIn("--push", args[0])
        self.assertIn(self.candidate.image + ":privacy-check", args[0])
        self.assertEqual(
            kwargs["input"].splitlines(),
            ["FROM scratch", "WORKDIR /placeholder", 'CMD ["/placeholder"]'],
        )
        inspect.assert_called_once_with(self.candidate.image + ":privacy-check")

    def test_initialize_never_writes_known_public_package(self):
        with (
            patch.object(release, "urlopen", return_value=BytesIO(b'{"visibility":"public"}')),
            patch.object(subprocess, "run") as run,
            self.assertRaisesRegex(RuntimeError, "公开"),
        ):
            self.candidate.initialize("test-token")
        run.assert_not_called()

    def test_private_package_is_accepted_without_logging_token(self):
        with patch.object(
            release, "urlopen", return_value=BytesIO(b'{"visibility":"private"}')
        ) as get:
            self.candidate.check_visibility("test-token")
        self.assertEqual(get.call_args.args[0].get_header("Authorization"), "Bearer test-token")
        self.assertTrue(get.call_args.args[0].full_url.endswith("/container/my-agent-private"))
        self.assertNotIn("test-token", str(self.report.call_args_list))

    def test_initialize_reuses_private_marker_without_pushing(self):
        denied = HTTPError("url", 401, "", {}, None)
        with (
            patch.object(release.Release, "check_visibility"),
            patch.object(release, "remote_digest", return_value=DIGEST),
            patch.object(
                release, "urlopen", side_effect=[BytesIO(b'{"token":"anon"}'), denied]
            ) as get,
            patch.object(subprocess, "run") as run,
        ):
            self.candidate.initialize("test-token")
        run.assert_not_called()
        request = get.call_args.args[0]
        self.assertEqual(
            request.full_url, f"https://ghcr.io/v2/demo/my-agent-private/manifests/{DIGEST}"
        )
        self.assertEqual(request.get_header("Authorization"), "Bearer anon")

    def test_initialize_denies_non_main_and_unknown_visibility(self):
        with patch.object(subprocess, "run") as run:
            with (
                patch.dict(os.environ, GITHUB_REF="refs/heads/dev"),
                self.assertRaises(RuntimeError),
            ):
                self.candidate.initialize("test-token")
            with (
                patch.object(release, "urlopen", side_effect=HTTPError("url", 403, "", {}, None)),
                self.assertRaises(HTTPError),
            ):
                self.candidate.initialize("test-token")
            run.assert_not_called()

    def test_privacy_loss_prevents_version_or_success(self):
        self.prepare_publish()
        self.private.side_effect = [None, RuntimeError("公开")]
        with self.assertRaisesRegex(RuntimeError, "公开"):
            self.publish()
        self.assertEqual(self.remote, {self.commit_ref: DIGEST})
        self.private.side_effect = [None, None, RuntimeError("公开")]
        with self.assertRaisesRegex(RuntimeError, "公开"):
            self.publish()
        self.assertNotIn("回拉复验通过", str(self.report.call_args_list))

    def test_registry_failures_are_not_missing_tags(self):
        for error in ["unauthorized", "connection refused", "token endpoint not found", ""]:
            with (
                self.subTest(error=error),
                patch.object(
                    release,
                    "docker",
                    side_effect=subprocess.CalledProcessError(1, ["docker"], stderr=error),
                ),
                self.assertRaises(subprocess.CalledProcessError),
            ):
                release.remote_digest("ghcr.io/demo/my-agent-private:v0.1.0")

    def test_known_missing_reference_and_corrupt_digest(self):
        ref = "ghcr.io/demo/my-agent-private:v0.1.0"
        missing = subprocess.CalledProcessError(1, ["docker"], stderr=f"ERROR: {ref}: not found")
        with patch.object(release, "docker", side_effect=missing):
            self.assertIsNone(release.remote_digest(ref))
        with patch.object(release, "docker", return_value='{"digest":"sha256:123"}'):
            with self.assertRaises(RuntimeError):
                release.remote_digest(ref)

    def test_workflow_token_is_removed_before_running_docker(self):
        """测试入口只把短期令牌交给可见性检查，子进程无法继承它。"""
        argv = ["release_image.py", "publish", VERSION, "--image-id", IMAGE_ID]
        with (
            patch.object(sys, "argv", argv),
            patch.dict(os.environ, GH_TOKEN="test-token"),
            patch.object(release.Release, "publish") as publish,
        ):
            release.main()
            publish.assert_called_once_with(IMAGE_ID, "test-token")
            self.assertNotIn("GH_TOKEN", os.environ)

    def prepare_publish(self):
        """用有状态的仓库替身模拟上传、回拉及其他发布者修改标签的时序。"""
        self.commit_ref, self.version_ref = (
            f"{self.candidate.image}:{tag}" for tag in self.candidate.tags
        )
        self.remote = {}
        self.local_id = IMAGE_ID
        self.pulled_id = IMAGE_ID

        def inspect(ref):
            return self.local_id if ref == self.candidate.local else self.pulled_id

        def docker(*args):
            if args[0] == "push":
                self.remote[args[1]] = DIGEST

        self.docker = self.enterContext(patch.object(release, "docker", side_effect=docker))
        self.smoke = self.enterContext(patch.object(release.Release, "smoke"))
        self.enterContext(patch.object(release.Release, "inspect", side_effect=inspect))
        self.enterContext(patch.object(release, "remote_digest", side_effect=self.remote.get))
        self.private = self.enterContext(patch.object(release.Release, "check_private"))

    def publish(self):
        return self.candidate.publish(IMAGE_ID, "test-token")

    def test_existing_version_stops_before_any_push(self):
        self.prepare_publish()
        self.remote[self.version_ref] = DIGEST
        with self.assertRaises(RuntimeError):
            self.publish()
        self.docker.assert_not_called()

    def test_untested_image_stops_before_any_push(self):
        self.prepare_publish()
        self.local_id = DIGEST
        with self.assertRaises(RuntimeError):
            self.publish()
        self.docker.assert_not_called()

    def test_failed_smoke_keeps_version_free_and_retry_only_adds_version(self):
        self.prepare_publish()
        self.smoke.side_effect = subprocess.CalledProcessError(1, ["check_image.py"])
        with self.assertRaises(subprocess.CalledProcessError):
            self.publish()
        self.assertEqual(self.remote, {self.commit_ref: DIGEST})
        self.assertNotIn("回拉复验通过", str(self.report.call_args_list))

        self.smoke.side_effect = None
        self.publish()
        self.assertEqual(self.smoke.call_count, 2)
        pushes = [item for item in self.docker.call_args_list if item.args[0] == "push"]
        self.assertEqual(pushes, [call("push", self.commit_ref), call("push", self.version_ref)])

    def test_concurrent_version_is_not_replaced_after_smoke(self):
        self.prepare_publish()
        self.smoke.side_effect = lambda _: self.remote.update({self.version_ref: IMAGE_ID})
        with self.assertRaises(RuntimeError):
            self.publish()
        self.assertEqual(self.remote[self.version_ref], IMAGE_ID)
        self.assertNotIn(call("push", self.version_ref), self.docker.call_args_list)

    def test_changed_commit_tag_stops_before_version_push(self):
        self.prepare_publish()
        self.smoke.side_effect = lambda _: self.remote.update({self.commit_ref: IMAGE_ID})
        with self.assertRaises(RuntimeError):
            self.publish()
        self.assertNotIn(self.version_ref, self.remote)

    def test_partial_release_with_different_build_stays_untouched(self):
        self.prepare_publish()
        self.remote[self.commit_ref] = DIGEST
        self.pulled_id = DIGEST
        with self.assertRaises(RuntimeError):
            self.publish()
        self.assertEqual(self.remote, {self.commit_ref: DIGEST})
        self.assertNotIn(call("push", self.commit_ref), self.docker.call_args_list)
        self.smoke.assert_not_called()

    def test_partial_push_only_records_the_tag_that_was_written(self):
        self.prepare_publish()

        def fail_version(*args):
            if args == ("push", self.version_ref):
                raise subprocess.CalledProcessError(1, ["docker", "push"])
            if args == ("push", self.commit_ref):
                self.remote[self.commit_ref] = DIGEST

        self.docker.side_effect = fail_version
        with self.assertRaises(subprocess.CalledProcessError):
            self.publish()
        reports = str(self.report.call_args_list)
        self.assertIn(self.commit_ref, reports)
        self.assertNotIn(f"已推送 {self.version_ref}", reports)
        self.assertNotIn("回拉复验通过", reports)

    def test_mismatched_remote_digests_cannot_report_success(self):
        self.prepare_publish()

        def inconsistent_push(*args):
            if args[0] == "push":
                self.remote[args[1]] = DIGEST if args[1] == self.commit_ref else IMAGE_ID

        self.docker.side_effect = inconsistent_push
        with self.assertRaises(RuntimeError):
            self.publish()
        self.assertNotIn("回拉复验通过", str(self.report.call_args_list))

    def test_publish_uses_same_image_then_rechecks_by_digest(self):
        self.prepare_publish()
        pinned = self.publish()
        self.assertEqual(pinned, f"{self.candidate.image}@{DIGEST}")
        pushes = [item for item in self.docker.call_args_list if item.args[0] == "push"]
        self.assertEqual(pushes, [call("push", self.commit_ref), call("push", self.version_ref)])
        self.docker.assert_any_call("pull", "--platform", "linux/amd64", pinned)
        self.smoke.assert_called_once_with(pinned)

    def test_pulled_image_must_be_the_tested_build(self):
        self.prepare_publish()
        self.pulled_id = DIGEST
        with self.assertRaises(RuntimeError):
            self.publish()
        self.assertNotIn(self.version_ref, self.remote)
        self.smoke.assert_not_called()
