"""M5.2 手动发布。构建和发布分步执行，发布只能使用已通过检查的本地镜像。"""

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def report(message: str) -> None:
    """将关键检查和已写入的引用同步到 Actions 摘要，便于排查部分成功。"""
    print(message, flush=True)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as output:
            print(f"- {message}", file=output)


def docker(*args: str) -> str:
    """仅捕获需解析的输出，构建进度和推送错误直接显示在作业日志中。"""
    capture = args[:2] in {("image", "inspect"), ("buildx", "imagetools")}
    result = subprocess.run(
        ["docker", *args], cwd=ROOT, check=True, text=True, capture_output=capture
    )
    return result.stdout.strip() if capture else ""


def remote_digest(ref: str) -> str | None:
    """仅明确的目标标签不存在可视为空位，鉴权、网络和解析失败都应阻断发布。"""
    try:
        raw = docker("buildx", "imagetools", "inspect", ref, "--format", "{{json .Manifest}}")
    except subprocess.CalledProcessError as exc:
        if exc.stderr.strip() == f"ERROR: {ref}: not found":
            return None
        raise
    digest = json.loads(raw).get("digest", "")
    if not DIGEST.fullmatch(digest):
        raise RuntimeError(f"仓库没有返回有效的清单摘要 {ref}")
    return digest


@dataclass(frozen=True)
class Release:
    """用相同的版本、提交和平台约束构建、推送、回拉三个阶段。"""

    version: str
    revision: str
    repository: str
    platform: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[0-9a-f]{40}", self.revision):
            raise ValueError("需要完整的 40 位提交 SHA")
        if not re.fullmatch(r"[a-zA-Z0-9-]+/[a-zA-Z0-9][a-zA-Z0-9._-]*", self.repository):
            raise ValueError("源仓库名应为 owner/repo")
        if self.platform not in {"linux/amd64", "linux/arm64"}:
            raise ValueError("仅支持 linux/amd64 或 linux/arm64")
        backend = tomllib.loads((ROOT / "backend/pyproject.toml").read_text())["project"]
        frontend = json.loads((ROOT / "frontend/package.json").read_text())
        if not re.fullmatch(r"v\d+\.\d+\.\d+", self.version):
            raise ValueError("版本格式应为 v主版本.次版本.修订号")
        if self.version[1:] != backend["version"] or self.version[1:] != frontend["version"]:
            raise ValueError("输入版本与前后端项目版本不一致")

    @property
    def local(self) -> str:
        return f"my-agent:candidate-{self.revision}-{self.platform.split('/')[1]}"

    @property
    def image(self) -> str:
        return f"ghcr.io/{self.package}"

    @property
    def tags(self) -> tuple[str, str]:
        return f"sha-{self.revision}", self.version

    @property
    def labels(self) -> dict[str, str]:
        return {
            "org.opencontainers.image.source": f"https://github.com/{self.repository}",
            "org.opencontainers.image.revision": self.revision,
            "org.opencontainers.image.version": self.version,
        }

    def check_context(self) -> None:
        """禁止从 PR、标签、其他分支或其他仓库借用这次发布。"""
        if (
            os.getenv("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.getenv("GITHUB_REF") != "refs/heads/main"
            or os.getenv("GITHUB_SHA") != self.revision
            or os.getenv("GITHUB_REPOSITORY") != self.repository
        ):
            raise RuntimeError("仅允许手动发布当前仓库 main 分支的指定提交")

    def check_ci(self, runs: list[dict]) -> None:
        """只看 ci.yml 对应提交最近一次主干检查，不回退使用旧的成功记录。"""
        self.check_context()
        run = runs[0] if runs else {}
        if (
            run.get("head_branch") != "main"
            or run.get("event") != "push"
            or run.get("head_sha") != self.revision
            or run.get("status") != "completed"
            or run.get("conclusion") != "success"
        ):
            raise RuntimeError("当前提交的主干 CI 尚未通过")
        url = f"https://github.com/{self.repository}/actions/runs/{run['id']}"
        report(f"[主干 CI]({url}) 通过 {self.repository} {self.revision}")

    def inspect(self, image: str) -> str:
        """本机镜像 ID 只用于同一构建机内比对，部署使用远端清单摘要。"""
        data = json.loads(docker("image", "inspect", image))[0]
        if f"{data['Os']}/{data['Architecture']}" != self.platform:
            raise RuntimeError("镜像目标架构不符")
        for key, value in self.labels.items():
            if data["Config"]["Labels"].get(key) != value:
                raise RuntimeError(f"镜像标签不符 {key}")
        if not DIGEST.fullmatch(data["Id"]):
            raise RuntimeError("镜像 ID 无效")
        return data["Id"]

    def smoke(self, image: str) -> None:
        """沿用 M5.1 的独立 Compose 项目，验证实际服务版本和持久化。"""
        subprocess.run(
            [
                sys.executable,
                "scripts/check_image.py",
                image,
                "--expected-version",
                self.version[1:],
            ],
            cwd=ROOT,
            env={**os.environ, "DOCKER_DEFAULT_PLATFORM": self.platform},
            check=True,
        )

    def build(self) -> str:
        """只构建一次，验证完成后将本机镜像 ID 传给同一作业的发布步骤。"""
        report(f"构建 {self.local} {self.version} {self.platform}")
        docker(
            "buildx",
            "build",
            "--load",
            "--platform",
            self.platform,
            "--provenance=false",
            "--build-arg",
            f"VCS_REF={self.revision}",
            "--label",
            f"org.opencontainers.image.version={self.version}",
            "--label",
            f"org.opencontainers.image.source=https://github.com/{self.repository}",
            "--tag",
            self.local,
            ".",
        )
        image_id = self.inspect(self.local)
        self.smoke(self.local)
        report(f"本地镜像检查通过 {image_id}")
        return image_id

    @property
    def package(self) -> str:
        """与曾公开的旧包隔离，源代码仓库标签仍指向原仓库。"""
        return f"{self.repository.lower()}-private"

    @property
    def marker(self) -> str:
        return f"{self.image}:privacy-check"

    def check_visibility(self, token: str) -> None:
        """仅接受明确的 private。404 也可能表示当前令牌没有权限。"""
        owner, name = self.package.split("/")
        url = f"https://api.github.com/users/{owner}/packages/container/{name}"
        request = Request(url, headers={"Authorization": f"Bearer {token}"})
        with urlopen(request, timeout=15) as response:
            if json.load(response).get("visibility") != "private":
                raise RuntimeError("同名镜像包已公开或可见性异常，停止私有发布")

    def check_private(self, token: str) -> None:
        """先证明登录后能读，再不带工作流凭据检查同一个清单。"""
        self.check_visibility(token)
        digest = remote_digest(self.marker)
        if not digest:
            raise RuntimeError("无法读取私有占位镜像，请先完成初始化")
        auth = Request(
            f"https://ghcr.io/token?service=ghcr.io&scope=repository:{self.package}:pull"
        )
        try:
            with urlopen(auth, timeout=15) as response:
                anonymous = json.load(response).get("token")
            if not anonymous:
                raise RuntimeError("GHCR 匿名授权响应异常")
            manifest = Request(
                f"https://ghcr.io/v2/{self.package}/manifests/{digest}",
                headers={
                    "Authorization": f"Bearer {anonymous}",
                    "Accept": (
                        "application/vnd.oci.image.manifest.v1+json, "
                        "application/vnd.docker.distribution.manifest.v2+json"
                    ),
                },
            )
            with urlopen(manifest, timeout=15):
                raise RuntimeError("占位镜像可匿名读取，停止发布")
        except HTTPError as exc:
            if exc.code not in (401, 403):
                raise
        report(f"私有检查通过 {self.marker} 已授权可读，匿名访问被拒")

    def initialize(self, token: str) -> None:
        """首次只发送内联 Dockerfile，不发送工作区或应用镜像。"""
        self.check_context()
        try:
            self.check_visibility(token)
        except HTTPError as exc:
            if exc.code != 404:
                raise
            report(f"初始化空白占位镜像 {self.marker}")
            subprocess.run(
                [
                    "docker",
                    "buildx",
                    "build",
                    "--platform",
                    self.platform,
                    "--provenance=false",
                    "--push",
                    "--tag",
                    self.marker,
                    "-",
                ],
                # 空目录使清单包含有效的层列表，避免部分 BuildKit 导出 layers: null。
                input='FROM scratch\nWORKDIR /placeholder\nCMD ["/placeholder"]\n',
                text=True,
                check=True,
            )
        self.check_private(token)

    def publish(self, image_id: str, token: str) -> str:
        """先按提交摘要回拉复验，成功后再写入发行版本。已有版本绝不重发。"""
        self.check_context()
        if self.inspect(self.local) != image_id:
            raise RuntimeError("本地镜像与已通过检查的镜像不一致")
        self.check_private(token)
        commit_ref, version_ref = (f"{self.image}:{tag}" for tag in self.tags)
        if remote_digest(version_ref) is not None:
            raise RuntimeError(f"拒绝覆盖已有镜像标签 {version_ref}")

        # 上一次可能只写入了提交标签。保留原引用，按摘要验证是否为同一份构建。
        digest = remote_digest(commit_ref)
        if digest is None:
            docker("tag", image_id, commit_ref)
            docker("push", commit_ref)
            report(f"已推送 {commit_ref}，等待回拉复验")
            digest = remote_digest(commit_ref)
            if not digest:
                raise RuntimeError(f"未能读取提交标签的清单摘要 {commit_ref}")
        else:
            report(f"保留已有提交标签 {commit_ref}，按原摘要重新验证 {digest}")

        pinned = f"{self.image}@{digest}"
        docker("pull", "--platform", self.platform, pinned)
        if self.inspect(pinned) != image_id:
            raise RuntimeError("按摘要回拉的镜像与已验证构建不一致")
        self.smoke(pinned)

        # 回拉和容器重建有时间开销。写发行标签前重新确认包及两个引用的状态。
        self.check_private(token)
        if remote_digest(commit_ref) != digest:
            raise RuntimeError(f"复验期间提交标签已改变 {commit_ref}，停止发布")
        if remote_digest(version_ref) is not None:
            raise RuntimeError(f"拒绝覆盖已有镜像标签 {version_ref}")
        docker("tag", image_id, version_ref)
        docker("push", version_ref)
        report(f"已推送 {version_ref}，等待摘要复核")
        if remote_digest(version_ref) != digest or remote_digest(commit_ref) != digest:
            raise RuntimeError("远端两标签与已复验的清单摘要不一致，禁止部署")
        self.check_private(token)
        report(f"回拉复验通过 {self.version} {self.platform} {pinned}")
        return pinned


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("check-ci", "build", "initialize", "publish"))
    parser.add_argument("version")
    parser.add_argument("--revision", default=os.getenv("GITHUB_SHA", ""))
    parser.add_argument("--repository", default=os.getenv("GITHUB_REPOSITORY", ""))
    parser.add_argument("--platform", default=os.getenv("RELEASE_PLATFORM", "linux/amd64"))
    parser.add_argument("--image-id")
    args = parser.parse_args()
    candidate = Release(args.version, args.revision, args.repository, args.platform)
    if args.stage == "check-ci":
        candidate.check_ci(json.load(sys.stdin).get("workflow_runs", []))
    elif args.stage == "build":
        image_id = candidate.build()
        if output := os.getenv("GITHUB_OUTPUT"):
            with Path(output).open("a", encoding="utf-8") as file:
                print(f"image_id={image_id}", file=file)
    else:
        # 只在此步骤使用短期令牌，避免传给 Docker 或镜像检查子进程。
        token = os.environ.pop("GH_TOKEN", "")
        if not token:
            parser.error("初始化或发布需要工作流令牌")
        if args.stage == "initialize":
            candidate.initialize(token)
            return
        if not args.image_id:
            parser.error("发布需要已通过检查的镜像 ID 和工作流令牌")
        candidate.publish(args.image_id, token)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"镜像流程停止，{error}")
