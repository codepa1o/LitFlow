package com.literature.dataset.survey;

import com.alibaba.fastjson.JSONArray;
import com.alibaba.fastjson.JSONObject;
import org.apache.hc.client5.http.classic.methods.HttpPost;
import org.apache.hc.client5.http.impl.classic.CloseableHttpClient;
import org.apache.hc.client5.http.impl.classic.CloseableHttpResponse;
import org.apache.hc.client5.http.impl.classic.HttpClients;
import org.apache.hc.core5.http.ContentType;
import org.apache.hc.core5.http.ParseException;
import org.apache.hc.core5.http.io.entity.EntityUtils;
import org.apache.hc.core5.http.io.entity.StringEntity;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.io.Reader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Optional;
import java.util.Properties;

/**
 * OpenAI 兼容 Chat Completions（支持自定义 baseUrl，如国内代理或 Azure OpenAI 需自行改路径）。
 * 密钥解析顺序：环境变量 {@code DEEPSEEK_API_KEY}、{@code OPENAI_API_KEY}、{@code LLM_API_KEY}，再到 {@code llm_config.properties}。
 */
public class LlmChatClient {
    private static final Logger logger = LoggerFactory.getLogger(LlmChatClient.class);

    /** 与启动目录无关时，依次尝试项目根与 data 下的配置文件 */
    private static final String[] CONFIG_PATHS = {
            "llm_config.properties",
            "data/llm_config.properties"
    };

    private final String apiKey;
    private final String baseUrl;
    /** 非空时直接使用该 URL 发 POST（兼容国内网关路径与官方不一致的情况） */
    private final String chatCompletionsUrl;
    private final String model;
    private final int maxTokens;
    private final double temperature;

    public LlmChatClient() {
        this(resolveDefault());
    }

    private LlmChatClient(Resolved cfg) {
        this(cfg.key, cfg.base, cfg.chatUrl, cfg.model, cfg.maxTokens, cfg.temperature);
        if (!cfg.key.isEmpty()) {
            String ep = !cfg.chatUrl.isEmpty()
                    ? cfg.chatUrl
                    : cfg.base + "/v1/chat/completions";
            logger.info("LLM 已就绪：模型 {}，POST {}", cfg.model, ep);
        }
    }

    private static final class Resolved {
        final String key;
        final String base;
        final String chatUrl;
        final String model;
        final int maxTokens;
        final double temperature;

        Resolved(String key, String base, String chatUrl, String model, int maxTokens, double temperature) {
            this.key = key;
            this.base = base;
            this.chatUrl = chatUrl != null ? chatUrl : "";
            this.model = model;
            this.maxTokens = maxTokens;
            this.temperature = temperature;
        }
    }

    private static Resolved resolveDefault() {
        Properties file = loadFirstConfigFile();
        String key = firstNonBlank(
                System.getenv("DEEPSEEK_API_KEY"),
                System.getenv("OPENAI_API_KEY"),
                System.getenv("LLM_API_KEY"),
                prop(file, "openai.api.key"),
                prop(file, "api.key"),
                prop(file, "OPENAI_API_KEY"));
        String base = trimSlash(firstNonBlank(
                System.getenv("LLM_BASE_URL"),
                prop(file, "llm.base.url"),
                "https://api.openai.com"));
        String chatUrl = firstNonBlank(
                System.getenv("LLM_CHAT_URL"),
                prop(file, "llm.chat.url"));
        String modelName = firstNonBlank(
                System.getenv("LLM_MODEL"),
                prop(file, "llm.model"),
                "gpt-4o-mini");
        int maxTok = parseIntEnv(System.getenv("LLM_MAX_TOKENS"), -1);
        if (maxTok <= 0) {
            maxTok = parseIntProp(file, "llm.max.tokens", 4096);
        }
        double temp = parseDoubleEnv(System.getenv("LLM_TEMPERATURE"), -1);
        if (temp < 0) {
            temp = parseDoubleProp(file, "llm.temperature", 0.25);
        }
        return new Resolved(key, base, chatUrl, modelName, maxTok, temp);
    }

    private static Properties loadFirstConfigFile() {
        for (String rel : CONFIG_PATHS) {
            Path p = Paths.get(rel);
            if (!Files.isRegularFile(p)) {
                continue;
            }
            try (Reader r = Files.newBufferedReader(p, StandardCharsets.UTF_8)) {
                Properties prop = new Properties();
                prop.load(r);
                logger.info("已读取 LLM 配置文件: {}", p.toAbsolutePath().normalize());
                return prop;
            } catch (IOException e) {
                logger.warn("读取 {} 失败: {}", rel, e.getMessage());
            }
        }
        return null;
    }

    private static String prop(Properties p, String key) {
        if (p == null) return "";
        String v = p.getProperty(key);
        return v != null ? v.trim() : "";
    }

    private static int parseIntProp(Properties p, String key, int def) {
        String s = prop(p, key);
        if (s.isEmpty()) return def;
        try {
            return Integer.parseInt(s);
        } catch (NumberFormatException e) {
            return def;
        }
    }

    private static double parseDoubleProp(Properties p, String key, double def) {
        String s = prop(p, key);
        if (s.isEmpty()) return def;
        try {
            return Double.parseDouble(s);
        } catch (NumberFormatException e) {
            return def;
        }
    }

    public LlmChatClient(String apiKey, String baseUrl, String model, int maxTokens, double temperature) {
        this(apiKey, baseUrl, "", model, maxTokens, temperature);
    }

    /**
     * @param chatCompletionsUrl 若非空，直接向该地址 POST（否则使用 baseUrl + /v1/chat/completions）
     */
    public LlmChatClient(String apiKey, String baseUrl, String chatCompletionsUrl, String model, int maxTokens, double temperature) {
        this.apiKey = apiKey != null ? apiKey.trim() : "";
        this.baseUrl = baseUrl != null ? baseUrl.trim() : "https://api.openai.com";
        this.chatCompletionsUrl = chatCompletionsUrl != null ? chatCompletionsUrl.trim() : "";
        this.model = model != null ? model.trim() : "gpt-4o-mini";
        this.maxTokens = maxTokens > 0 ? maxTokens : 4096;
        this.temperature = temperature;
    }

    public boolean isConfigured() {
        return !apiKey.isEmpty();
    }

    public String getModel() {
        return model;
    }

    /**
     * @return 若未配置 API Key，返回 empty
     */
    public Optional<String> chat(String systemPrompt, String userPrompt) throws IOException {
        if (!isConfigured()) {
            return Optional.empty();
        }

        String url = !chatCompletionsUrl.isEmpty()
                ? chatCompletionsUrl
                : baseUrl + "/v1/chat/completions";
        JSONObject body = new JSONObject();
        body.put("model", model);
        body.put("temperature", temperature);
        body.put("max_tokens", maxTokens);
        JSONArray messages = new JSONArray();
        JSONObject sys = new JSONObject();
        sys.put("role", "system");
        sys.put("content", systemPrompt);
        messages.add(sys);
        JSONObject usr = new JSONObject();
        usr.put("role", "user");
        usr.put("content", userPrompt);
        messages.add(usr);
        body.put("messages", messages);

        String jsonBody = body.toJSONString();

        try (CloseableHttpClient client = HttpClients.createDefault()) {
            HttpPost post = new HttpPost(url);
            post.setHeader("Authorization", "Bearer " + apiKey);
            post.setHeader("Content-Type", "application/json");
            post.setEntity(new StringEntity(jsonBody, ContentType.APPLICATION_JSON));

            try (CloseableHttpResponse response = client.execute(post)) {
                int code = response.getCode();
                String resp;
                try {
                    resp = response.getEntity() != null
                            ? EntityUtils.toString(response.getEntity(), StandardCharsets.UTF_8)
                            : "";
                } catch (ParseException e) {
                    throw new IOException("解析 LLM 响应体失败", e);
                }
                if (code < 200 || code >= 300) {
                    logger.warn("LLM HTTP {}: {}", code, truncate(resp, 800));
                    throw new IOException("LLM 请求失败 HTTP " + code + ": " + truncate(resp, 500));
                }
                JSONObject root = JSONObject.parseObject(resp);
                JSONArray choices = root.getJSONArray("choices");
                if (choices == null || choices.isEmpty()) {
                    throw new IOException("LLM 响应无 choices");
                }
                JSONObject msg = choices.getJSONObject(0).getJSONObject("message");
                String content = msg.getString("content");
                if (content == null) {
                    content = "";
                }
                return Optional.of(content);
            }
        }
    }

    private static String truncate(String s, int max) {
        if (s == null) return "";
        return s.length() <= max ? s : s.substring(0, max) + "…";
    }

    private static String firstNonBlank(String... parts) {
        if (parts == null) {
            return "";
        }
        for (String s : parts) {
            if (s != null && !s.trim().isEmpty()) {
                return s.trim();
            }
        }
        return "";
    }

    private static String trimSlash(String u) {
        if (u == null) return "";
        return u.endsWith("/") ? u.substring(0, u.length() - 1) : u;
    }

    private static int parseIntEnv(String s, int def) {
        if (s == null || s.isBlank()) return def;
        try {
            return Integer.parseInt(s.trim());
        } catch (NumberFormatException e) {
            return def;
        }
    }

    private static double parseDoubleEnv(String s, double def) {
        if (s == null || s.isBlank()) return def;
        try {
            return Double.parseDouble(s.trim());
        } catch (NumberFormatException e) {
            return def;
        }
    }
}
