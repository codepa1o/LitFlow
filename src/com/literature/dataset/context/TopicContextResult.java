package com.literature.dataset.context;

import com.literature.dataset.Paper;

import java.util.List;

/**
 * {@link com.literature.dataset.context.TopicContextService#generateContext(String, int)} 的一次计算结果：
 * 规范化后的主题短语、拼好的长上下文文本、入选的代表论文列表（有序，一般按相关度与年份等排序）。
 */
public class TopicContextResult {
    private final String topic;
    private final String contextText;
    private final List<Paper> representativePapers;

    public TopicContextResult(String topic, String contextText, List<Paper> representativePapers) {
        this.topic = topic;
        this.contextText = contextText;
        this.representativePapers = representativePapers;
    }

    public String getTopic() {
        return topic;
    }

    public String getContextText() {
        return contextText;
    }

    public List<Paper> getRepresentativePapers() {
        return representativePapers;
    }
}

