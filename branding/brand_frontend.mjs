import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const BRAND = "LitFlow";
const brandToken = /(?<![A-Za-z0-9_])(?:DeerFlow|Deerflow)(?![A-Za-z0-9_])/g;
const textExtensions = new Set([".ts", ".tsx", ".js", ".jsx", ".css", ".json"]);

const projectRoot = path.resolve(process.argv[2] ?? "/app/frontend");
const overridesRoot = path.resolve(
  process.argv[3] ?? fileURLToPath(new URL("./overrides", import.meta.url)),
);

const excludedSourcePrefixes = [
  "src/components/landing",
  "src/content",
  "src/app/[lang]/docs",
  "src/app/blog",
  "src/app/fonts",
];

function isExcluded(relativePath) {
  return excludedSourcePrefixes.some(
    (prefix) =>
      relativePath === prefix || relativePath.startsWith(`${prefix}/`),
  );
}

async function collectFiles(targetPath) {
  const stat = await fs.stat(targetPath);
  if (stat.isFile()) return [targetPath];
  if (!stat.isDirectory()) return [];
  const relative = path
    .relative(projectRoot, targetPath)
    .replaceAll("\\", "/");
  if (isExcluded(relative)) return [];
  const entries = await fs.readdir(targetPath, { withFileTypes: true });
  const nested = await Promise.all(
    entries
      .filter((entry) => entry.name !== "node_modules" && entry.name !== ".next")
      .map((entry) => collectFiles(path.join(targetPath, entry.name))),
  );
  return nested.flat();
}

function replaceBrand(text) {
  return text
    .replace(/🦌\s*(?:DeerFlow|Deerflow|LitFlow)/g, BRAND)
    .replace(/(\\[nrt])(?:DeerFlow|Deerflow)(?![A-Za-z0-9_])/g, `$1${BRAND}`)
    .replace(
      /https:\/\/github\.com\/bytedance\/deer-flow\/issues/g,
      "https://github.com/codepa1o/LitFlow/issues",
    )
    .replace(
      /https:\/\/github\.com\/bytedance\/deer-flow/g,
      "https://github.com/codepa1o/LitFlow",
    )
    .replace(
      /https?:\/\/deerflow\.tech\/?/g,
      "https://github.com/codepa1o/LitFlow",
    )
    .replace(
      /mailto:support@deerflow\.tech/g,
      "https://github.com/codepa1o/LitFlow/issues",
    )
    .replace(brandToken, BRAND);
}

function replaceAll(text, replacements) {
  let output = text;
  for (const [search, replacement] of replacements) {
    if (!output.includes(search)) {
      console.warn(`[litflow-brand] expected text not found: ${search}`);
      continue;
    }
    output = output.split(search).join(replacement);
  }
  return output;
}

// 仅缩短新对话介绍，保留原有标题、输入提示和快捷功能。
function simplifyGreeting(content, chinese) {
  const intro = chinese
    ? "欢迎使用 LitFlow，查找文献、分析数据，探索你的研究问题。"
    : "Welcome to LitFlow. Find papers, analyze data, and explore your research questions.";
  let matched = false;
  const result = content.replace(
    /(["'`])((?:(?!\1)[^\\\r\n]|\\.)*)\1/g,
    (literal, quote, value) => {
      if (chinese ? /欢迎使用.*超级智能体/.test(value) : /welcome to .*super agent/i.test(value)) {
        matched = true;
        return quote + intro + quote;
      }
      return literal;
    },
  );
  if (chinese && !matched && !result.includes(intro)) {
    console.warn("[litflow-brand] 未找到新对话欢迎段落，请检查基础镜像的中文文案");
  }
  return result;
}

async function patchFile(filePath) {
  const relative = path.relative(projectRoot, filePath).replaceAll("\\", "/");
  const extension = path.extname(filePath).toLowerCase();
  if (!textExtensions.has(extension)) return;

  let content = await fs.readFile(filePath, "utf8");
  const original = content;
  content = replaceBrand(content);

  if (relative === "src/components/workspace/workspace-header.tsx") {
    content = replaceAll(content, [
      ["              DF\n", "              LF\n"],
    ]);
  }

  if (relative === "src/app/layout.tsx") {
    // 仅在新对话路由调整欢迎说明的样式，不替换宿主组件。
    if (!content.includes('from "./litflow-new-chat"')) {
      if (!content.includes("</body>")) {
        console.warn("[litflow-brand] 未定位到布局 body，跳过新对话间距调整");
      } else {
        content = content.replace("</body>", "<LitFlowNewChat />\n      </body>");
        const firstImport = content.search(/^import\s/m);
        const at = firstImport < 0 ? content.length : firstImport;
        content = content.slice(0, at) + 'import LitFlowNewChat from "./litflow-new-chat";\n' + content.slice(at);
      }
    }
    content = replaceAll(content, [
      [
        'description: "A LangChain-based framework for building super agents.",',
        'description: "LitFlow literature knowledge graph and evidence-grounded survey workspace.",',
      ],
    ]);
  }

  if (
    relative === "src/components/workspace/settings/memory-settings-page.tsx"
  ) {
    content = replaceAll(content, [
      ["deerflow-memory-", "litflow-memory-"],
    ]);
  }

  if (relative === "src/core/i18n/locales/zh-CN.ts") {
    content = simplifyGreeting(content, true);
    content = replaceAll(content, [
      ['leadAgent: "默认智能体"', 'leadAgent: "LitFlow"'],
      [
        "可由 Lead Agent 和已授权 Custom Agent 派遣、执行边界明确任务的复用型工作智能体。",
        "可由 LitFlow 和已授权自定义智能体派遣、执行边界明确任务的复用型工作智能体。",
      ],
      [
        'officialWebsite: "访问 LitFlow 官方网站"',
        'officialWebsite: "访问 LitFlow 项目主页"',
      ],
    ]);
  }

  if (relative === "src/core/i18n/locales/en-US.ts") {
    content = simplifyGreeting(content, false);
    content = replaceAll(content, [
      ['leadAgent: "Default agent"', 'leadAgent: "LitFlow"'],
      [
        '"Reusable workers that the Lead Agent and permitted Custom Agents can delegate bounded tasks to."',
        '"Reusable workers that LitFlow and permitted Custom Agents can delegate bounded tasks to."',
      ],
      [
        'officialWebsite: "LitFlow\'s official website"',
        'officialWebsite: "LitFlow project homepage"',
      ],
    ]);
  }

  if (content !== original) {
    await fs.writeFile(filePath, content, "utf8");
  }
}

async function copyOverrides(sourceRoot, destinationRoot) {
  const files = await collectFiles(sourceRoot);
  for (const source of files) {
    const relative = path.relative(sourceRoot, source);
    const destination = path.join(destinationRoot, relative);
    await fs.mkdir(path.dirname(destination), { recursive: true });
    await fs.copyFile(source, destination);
  }
}

const targets = new Set(
  await collectFiles(path.join(projectRoot, "src")),
);

for (const file of targets) {
  await patchFile(file);
}

await copyOverrides(overridesRoot, projectRoot);
console.log(`[litflow-brand] branded ${targets.size} frontend files`);
