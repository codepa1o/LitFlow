import { mountLiteratureWorkbench } from "./chunks/workbench.mjs";

export default {
  apiVersion: 1,
  module: "literature.v1",
  icon: "book-open",
  surfaces: [
    {
      id: "workbench",
      slot: "page",
      title: "LitFlow — Literature Knowledge Graph",
      navigation: {
        label: "LitFlow — Literature Knowledge Graph",
        labelZh: "LitFlow 文献知识图谱",
        icon: "book-open",
      },
      mount: mountLiteratureWorkbench,
    },
  ],
};
