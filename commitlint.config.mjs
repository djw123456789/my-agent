/**
 * Commitlint 校验配置（对应 docs/ARCHITECTURE.md 6.1 约定式提交规范）。
 *
 * 直接内联 Conventional Commits 解析正则与规则，避免在无根目录 node_modules 时
 * 通过 npx 运行 commitlint 出现 extends 预设模块解析失败。
 */
export default {
  // 关闭内置默认忽略规则，禁止 Merge / Revert "..." / fixup! / 纯版本号等非约定式标题绕过校验
  defaultIgnores: false,
  parserPreset: {
    parserOpts: {
      // 支持 <type>: <摘要>、<type>(<scope>): <摘要> 以及破坏性变更 <type>!: / <type>(<scope>)!:
      headerPattern: /^(\w+)(?:\(([^)]+)\))?!?: (.+)$/,
      breakingHeaderPattern: /^(\w+)(?:\(([^)]+)\))?!: (.+)$/,
      headerCorrespondence: ["type", "scope", "subject"],
      noteKeywords: ["BREAKING CHANGE", "BREAKING-CHANGE"],
    },
  },
  rules: {
    "body-leading-blank": [1, "always"],
    "body-max-line-length": [2, "always", 100],
    "footer-leading-blank": [1, "always"],
    "footer-max-line-length": [2, "always", 100],
    "header-max-length": [2, "always", 100],
    "header-trim": [2, "always"],
    // 关闭英文句首大小写限制，支持中文摘要及以专有名词（如 GitHub / FastAPI / SQLite）开头的摘要
    "subject-case": [0],
    "subject-empty": [2, "never"],
    "subject-full-stop": [2, "never", "."],
    "type-case": [2, "always", "lower-case"],
    "type-empty": [2, "never"],
    "type-enum": [
      2,
      "always",
      [
        "feat",
        "fix",
        "docs",
        "test",
        "refactor",
        "perf",
        "build",
        "ci",
        "chore",
        "revert",
      ],
    ],
  },
};
