package com.literature.dataset.survey;



/**

 * 综述草案辅助文案。结构化提示词见 {@link com.literature.dataset.survey.structuring.StructuredSurveyPrompts}。

 */

public final class SurveyPromptTemplates {



    private SurveyPromptTemplates() {}



    /**

     * 未配置 API Key 时的 Markdown 抬头说明。

     */

    public static String fallbackDryRunNotice(String topic) {

        return ""

                + "# 结构化综述（未调用 LLM）\n\n"

                + "未检测到环境变量 `OPENAI_API_KEY`（或 `LLM_API_KEY`）/ 配置文件中的密钥，已跳过远程模型调用。\n\n"

                + "下方仍包含 **机器预抽取的摘要证据片段**；请将后续「用户提示词」复制到 ChatGPT / 通义等工具以获取 JSON。\n\n"

                + "主题：「" + topic + "」\n\n";

    }

}

