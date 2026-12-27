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

async function patchLitFlowKnowledgeUi(projectRoot) {
  const chatPage = path.join(
    projectRoot,
    "src/components/workspace/chats/chat-page.tsx",
  );
  let chat = await fs.readFile(chatPage, "utf8");
  const chatBoxStart = chat.indexOf("<ChatBox");
  const chatBoxOpeningEnd =
    chatBoxStart >= 0 ? chat.indexOf(">", chatBoxStart) : -1;
  const chatBoxOpeningTag =
    chatBoxStart >= 0 && chatBoxOpeningEnd >= 0
      ? chat.slice(chatBoxStart, chatBoxOpeningEnd + 1)
      : "";
  if (!chatBoxOpeningTag.includes("knowledgeScopeControl=")) {
    console.warn(
      "[litflow-brand] 基础镜像的 ChatBox 尚未提供 knowledgeScopeControl，跳过知识库开关补丁",
    );
    return;
  }

  const knowledgeImport =
    'import {\n' +
    '  LitFlowKnowledgeControl,\n' +
    '  LITFLOW_KNOWLEDGE_MODE_KEY,\n' +
    '  useLitFlowKnowledgeMode,\n' +
    '} from "@/components/workspace/litflow-knowledge";\n\n';
  if (!chat.includes('from "@/components/workspace/litflow-knowledge"')) {
    const chatBoxImport = 'import { ChatBox } from "./chat-box";';
    if (!chat.includes(chatBoxImport)) {
      throw new Error("[litflow-brand] 未找到 ChatPage 的 ChatBox 导入位置");
    }
    chat = chat.replace(chatBoxImport, knowledgeImport + chatBoxImport);
  }

  const threadChatHook =
    "  const { threadId, setThreadId, isNewThread, setIsNewThread, isMock } =\n" +
    "    useThreadChat();";
  if (!chat.includes("const litflowKnowledge = useLitFlowKnowledgeMode(")) {
    if (!chat.includes(threadChatHook)) {
      throw new Error("[litflow-brand] 未找到 ChatPage 的 useThreadChat 调用");
    }
    chat = chat.replace(
      threadChatHook,
      `${threadChatHook}\n  const litflowKnowledge = useLitFlowKnowledgeMode(\n    threadId,\n    user?.id,\n    isNewThread,\n  );`,
    );
  }

  const legacyScopedOptions =
    "      const scopedOptions = currentKnowledgeScopeSnapshot\n" +
    "        ? {\n" +
    "            ...options,\n" +
    "            additionalKwargs: {\n" +
    "              ...options?.additionalKwargs,\n" +
    "              [KNOWLEDGE_SCOPE_KEY]: currentKnowledgeScopeSnapshot,\n" +
    "            },\n" +
    "          }\n" +
    "        : options;";
  const knowledgeScopedOptions =
    "      const scopedOptions = {\n" +
    "        ...options,\n" +
    "        additionalKwargs: {\n" +
    "          ...options?.additionalKwargs,\n" +
    "          ...(currentKnowledgeScopeSnapshot\n" +
    "            ? { [KNOWLEDGE_SCOPE_KEY]: currentKnowledgeScopeSnapshot }\n" +
    "            : {}),\n" +
    "          [LITFLOW_KNOWLEDGE_MODE_KEY]: litflowKnowledge.enabled,\n" +
    "        },\n" +
    "      };";
  if (!chat.includes(knowledgeScopedOptions)) {
    if (!chat.includes(legacyScopedOptions)) {
      throw new Error("[litflow-brand] 未找到 ChatPage 消息元数据组装位置");
    }
    chat = chat.replace(legacyScopedOptions, knowledgeScopedOptions);
  }

  if (!chat.includes("LITFLOW_KNOWLEDGE_MODE_KEY]: litflowKnowledge.enabled")) {
    throw new Error("[litflow-brand] LitFlow 知识库消息标记未写入 ChatPage");
  }

  const humanInputAnchor =
    "            hide_from_ui: true,\n" +
    "            human_input_response: response,\n" +
    "            ...(currentKnowledgeScopeSnapshot\n" +
    "              ? { [KNOWLEDGE_SCOPE_KEY]: currentKnowledgeScopeSnapshot }\n" +
    "              : {}),\n" +
    "          },";
  const humanInputReplacement =
    "            hide_from_ui: true,\n" +
    "            human_input_response: response,\n" +
    "            ...(currentKnowledgeScopeSnapshot\n" +
    "              ? { [KNOWLEDGE_SCOPE_KEY]: currentKnowledgeScopeSnapshot }\n" +
    "              : {}),\n" +
    "            [LITFLOW_KNOWLEDGE_MODE_KEY]: litflowKnowledge.enabled,\n" +
    "          },";
  if (!chat.includes(humanInputReplacement)) {
    if (!chat.includes(humanInputAnchor)) {
      throw new Error("[litflow-brand] 未找到 ChatPage 人工输入元数据位置");
    }
    chat = chat.replace(humanInputAnchor, humanInputReplacement);
  }

  const editAnchor =
    "        replacementText,\n" +
    "        currentKnowledgeScopeSnapshot\n" +
    "          ? { [KNOWLEDGE_SCOPE_KEY]: currentKnowledgeScopeSnapshot }\n" +
    "          : undefined,\n" +
    "      ),";
  const editReplacement =
    "        replacementText,\n" +
    "        {\n" +
    "          ...(currentKnowledgeScopeSnapshot\n" +
    "            ? { [KNOWLEDGE_SCOPE_KEY]: currentKnowledgeScopeSnapshot }\n" +
    "            : {}),\n" +
    "          [LITFLOW_KNOWLEDGE_MODE_KEY]: litflowKnowledge.enabled,\n" +
    "        },\n" +
    "      ),";
  if (!chat.includes(editReplacement)) {
    if (!chat.includes(editAnchor)) {
      throw new Error("[litflow-brand] 未找到 ChatPage 编辑重试元数据位置");
    }
    chat = chat.replace(editAnchor, editReplacement);
  }

  chat = chat.replace(
    "    [\n      currentKnowledgeScopeSnapshot,\n      sendMessage,\n      threadId,",
    "    [\n      currentKnowledgeScopeSnapshot,\n      litflowKnowledge.enabled,\n      sendMessage,\n      threadId,",
  );
  chat = chat.replace(
    "    [currentKnowledgeScopeSnapshot, sendMessage, threadId],",
    "    [\n      currentKnowledgeScopeSnapshot,\n      litflowKnowledge.enabled,\n      sendMessage,\n      threadId,\n    ],",
  );
  chat = chat.replace(
    "    [currentKnowledgeScopeSnapshot, editAndRegenerateMessage, threadId],",
    "    [\n      currentKnowledgeScopeSnapshot,\n      editAndRegenerateMessage,\n      litflowKnowledge.enabled,\n      threadId,\n    ],",
  );

  const legacySelector =
    "                      knowledgeScopeControl={\n" +
    "                        selectorVisible && knowledgeScope ? (\n" +
    "                          <KnowledgeScopeSelector\n" +
    "                            agentName=\"lead_agent\"\n" +
    "                            disabled={thread.isLoading || isUploading}\n" +
    "                            selection={knowledgeScope}\n" +
    "                            onChange={setKnowledgeScope}\n" +
    "                          />\n" +
    "                        ) : undefined\n" +
    "                      }";
  const knowledgeSelector =
    "                      knowledgeScopeControl={\n" +
    "                        <>\n" +
    "                          {selectorVisible && knowledgeScope ? (\n" +
    "                            <KnowledgeScopeSelector\n" +
    "                              agentName=\"lead_agent\"\n" +
    "                              disabled={thread.isLoading || isUploading}\n" +
    "                              selection={knowledgeScope}\n" +
    "                              onChange={setKnowledgeScope}\n" +
    "                            />\n" +
    "                          ) : null}\n" +
    "                          <LitFlowKnowledgeControl\n" +
    "                            disabled={isMock || thread.isLoading || isUploading}\n" +
    "                            mode={litflowKnowledge}\n" +
    "                          />\n" +
    "                        </>\n" +
    "                      }";
  if (!chat.includes("<LitFlowKnowledgeControl")) {
    if (!chat.includes(legacySelector)) {
      throw new Error("[litflow-brand] 未找到 ChatPage 知识库控件位置");
    }
    chat = chat.replace(legacySelector, knowledgeSelector);
  }
  await fs.writeFile(chatPage, chat, "utf8");

  const messageItem = path.join(
    projectRoot,
    "src/components/workspace/messages/message-list-item.tsx",
  );
  let item = await fs.readFile(messageItem, "utf8");
  if (!item.includes('from "../litflow-knowledge"')) {
    const knowledgePanelImport =
      'import { KnowledgeSourcesPanel } from "../citations/knowledge-source";';
    if (!item.includes(knowledgePanelImport)) {
      throw new Error("[litflow-brand] 未找到消息组件知识来源导入位置");
    }
    item = item.replace(
      knowledgePanelImport,
      `${knowledgePanelImport}\nimport { LitFlowRagEvidence } from "../litflow-knowledge";`,
    );
  }
  const knowledgePanelRender =
    '      <KnowledgeSourcesPanel content={contentToDisplay} />';
  if (!item.includes("<LitFlowRagEvidence")) {
    if (!item.includes(knowledgePanelRender)) {
      throw new Error("[litflow-brand] 未找到消息组件知识来源渲染位置");
    }
    item = item.replace(
      knowledgePanelRender,
      `${knowledgePanelRender}\n      <LitFlowRagEvidence message={message} />`,
    );
  }
  await fs.writeFile(messageItem, item, "utf8");
}

async function patchLitFlowWechatSettings(projectRoot) {
  const dialogPath = path.join(
    projectRoot,
    "src/components/workspace/settings/settings-dialog.tsx",
  );
  let dialog = await fs.readFile(dialogPath, "utf8");
  const oldLoader =
    "const ChannelsSettingsPage = dynamic(\n" +
    "  () =>\n" +
    '    import("./channels-settings-page").then(\n' +
    "      (module) => module.ChannelsSettingsPage,\n" +
    "    ),\n" +
    "  { loading: SettingsPageLoading },\n" +
    ");";
  const newLoader =
    "const LitFlowWechatSettingsPage = dynamic(\n" +
    "  () =>\n" +
    '    import("./litflow-wechat-settings-page").then(\n' +
    "      (module) => module.LitFlowWechatSettingsPage,\n" +
    "    ),\n" +
    "  { loading: SettingsPageLoading },\n" +
    ");";
  if (!dialog.includes(newLoader)) {
    if (!dialog.includes(oldLoader)) {
      throw new Error("[litflow-brand] 未找到渠道设置页动态导入位置");
    }
    dialog = dialog.replace(oldLoader, newLoader);
  }
  const oldRender = '{activeId === "channels" && <ChannelsSettingsPage />}';
  const newRender =
    '{activeId === "channels" && <LitFlowWechatSettingsPage />}';
  if (!dialog.includes(newRender)) {
    if (!dialog.includes(oldRender)) {
      throw new Error("[litflow-brand] 未找到渠道设置页渲染位置");
    }
    dialog = dialog.replace(oldRender, newRender);
  }
  await fs.writeFile(dialogPath, dialog, "utf8");
}

const targets = new Set(
  await collectFiles(path.join(projectRoot, "src")),
);

for (const file of targets) {
  await patchFile(file);
}

await patchLitFlowKnowledgeUi(projectRoot);
await patchLitFlowWechatSettings(projectRoot);
await copyOverrides(overridesRoot, projectRoot);
console.log(`[litflow-brand] branded ${targets.size} frontend files`);
