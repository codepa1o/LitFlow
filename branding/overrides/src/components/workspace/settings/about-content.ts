import { APP_VERSION } from "@/version";

export const aboutMarkdown = `# LitFlow ${APP_VERSION}

LitFlow is a research literature knowledge graph and evidence-grounded survey workspace. It brings paper search, topic evolution, graph exploration, and survey drafting into one agent-assisted workflow.

## Core Capabilities

* **Literature Search**: Search the local corpus by keyword or semantic similarity, and query external scholarly sources when needed.
* **Topic Evolution**: Explore annual research trends, influential papers, and topic relationships.
* **Knowledge Graph**: Inspect papers, topics, authors, venues, and their connections.
* **Evidence-Grounded Surveys**: Generate and review structured survey drafts with traceable paper evidence.
* **Agent Tools**: Call LitFlow capabilities directly from the workspace agent.

## Open Source Attribution

LitFlow is built on the open-source **DeerFlow** project. We gratefully acknowledge the DeerFlow authors and contributors and retain the original MIT license attribution.

- **DeerFlow**: [github.com/bytedance/deer-flow](https://github.com/bytedance/deer-flow)
- **Original website**: [deerflow.tech](https://deerflow.tech/)
- **Original authors**: [Daniel Walnut](https://github.com/hetaoBackend/), [Henry Li](https://github.com/magiccube/)
- **License**: **MIT License**

DeerFlow is an open-source super-agent harness for orchestrating sub-agents, memory, tools, skills, and sandboxes. LitFlow builds its literature-domain experience on top of that foundation.

## Thanks

We also thank the open-source projects that make LitFlow possible, including LangChain, LangGraph, Next.js, FastAPI, PostgreSQL, Neo4j, and the broader developer community.
`;
