package com.literature.dataset.survey.structuring;

import com.alibaba.fastjson.JSONArray;
import com.alibaba.fastjson.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * 结构化综述草稿聚合：经典四段叙述（核心观点/脉络/代表工作/未来）+ 分主题深入 + 术语 + 证据表。
 */
public final class StructuredSurveyDraft {

    private final String topic;
    /** 核心观点（须可标注 [Sx]） */
    private final String coreViewpoints;
    /** 发展脉络 */
    private final String developmentTrajectory;
    /** 代表工作与里程碑 */
    private final String representativeWorkHighlights;
    private final List<Segment> segments;
    private final List<TermDefinition> termDefinitions;
    private final List<String> futureDirections;
    private final List<String> revisionNotes;
    private final List<PaperEvidenceRow> paperEvidenceRows;
    private final String parseWarning;
    private final String rawLlmJson;

    public StructuredSurveyDraft(String topic,
                                 String coreViewpoints,
                                 String developmentTrajectory,
                                 String representativeWorkHighlights,
                                 List<Segment> segments,
                                 List<TermDefinition> termDefinitions,
                                 List<String> futureDirections,
                                 List<String> revisionNotes,
                                 List<PaperEvidenceRow> paperEvidenceRows,
                                 String parseWarning,
                                 String rawLlmJson) {
        this.topic = topic != null ? topic : "";
        this.coreViewpoints = coreViewpoints != null ? coreViewpoints : "";
        this.developmentTrajectory = developmentTrajectory != null ? developmentTrajectory : "";
        this.representativeWorkHighlights = representativeWorkHighlights != null ? representativeWorkHighlights : "";
        this.segments = segments != null ? List.copyOf(segments) : List.of();
        this.termDefinitions = termDefinitions != null ? List.copyOf(termDefinitions) : List.of();
        this.futureDirections = futureDirections != null ? List.copyOf(futureDirections) : List.of();
        this.revisionNotes = revisionNotes != null ? List.copyOf(revisionNotes) : List.of();
        this.paperEvidenceRows = paperEvidenceRows != null ? List.copyOf(paperEvidenceRows) : List.of();
        this.parseWarning = parseWarning;
        this.rawLlmJson = rawLlmJson;
    }

    public static StructuredSurveyDraft evidenceOnly(String topic, List<PaperEvidenceRow> rows, String note) {
        List<String> notes = new ArrayList<>();
        if (note != null && !note.isBlank()) {
            notes.add(note);
        }
        return new StructuredSurveyDraft(topic, "", "", "", List.of(), List.of(), List.of(), notes,
                rows, null, null);
    }

    public static StructuredSurveyDraft withParseFailure(String topic,
                                                         List<PaperEvidenceRow> rows,
                                                         String warning,
                                                         String rawLlmJson) {
        List<String> notes = new ArrayList<>();
        notes.add(warning);
        return new StructuredSurveyDraft(topic, "", "", "", List.of(), List.of(), List.of(), notes,
                rows, warning, rawLlmJson);
    }

    public String getTopic() {
        return topic;
    }

    public String getCoreViewpoints() {
        return coreViewpoints;
    }

    public String getDevelopmentTrajectory() {
        return developmentTrajectory;
    }

    public String getRepresentativeWorkHighlights() {
        return representativeWorkHighlights;
    }

    public List<Segment> getSegments() {
        return segments;
    }

    public List<TermDefinition> getTermDefinitions() {
        return termDefinitions;
    }

    public List<String> getFutureDirections() {
        return futureDirections;
    }

    public List<String> getRevisionNotes() {
        return revisionNotes;
    }

    public List<PaperEvidenceRow> getPaperEvidenceRows() {
        return paperEvidenceRows;
    }

    public String getParseWarning() {
        return parseWarning;
    }

    public String getRawLlmJson() {
        return rawLlmJson;
    }

    public JSONObject toJsonObject() {
        JSONObject j = new JSONObject();
        j.put("topic", topic);
        j.put("parseWarning", parseWarning);
        j.put("coreViewpoints", coreViewpoints);
        j.put("developmentTrajectory", developmentTrajectory);
        j.put("representativeWorkHighlights", representativeWorkHighlights);

        JSONArray segs = new JSONArray();
        for (Segment s : segments) {
            JSONObject sj = new JSONObject();
            sj.put("title", s.getTitle());
            sj.put("overview", s.getOverview());
            JSONArray claims = new JSONArray();
            for (Claim c : s.getClaims()) {
                JSONObject cj = new JSONObject();
                cj.put("text", c.getText());
                cj.put("refIds", new JSONArray(c.getRefIds()));
                cj.put("quote", c.getQuote());
                claims.add(cj);
            }
            sj.put("claims", claims);
            segs.add(sj);
        }
        j.put("segments", segs);

        JSONArray terms = new JSONArray();
        for (TermDefinition t : termDefinitions) {
            JSONObject tj = new JSONObject();
            tj.put("term", t.getTerm());
            tj.put("definition", t.getDefinition());
            tj.put("refIds", new JSONArray(t.getRefIds()));
            tj.put("quote", t.getQuote());
            terms.add(tj);
        }
        j.put("termDefinitions", terms);

        j.put("futureDirections", new JSONArray(futureDirections));
        j.put("revisionNotes", new JSONArray(revisionNotes));

        JSONArray papers = new JSONArray();
        for (PaperEvidenceRow r : paperEvidenceRows) {
            JSONObject pj = new JSONObject();
            pj.put("refId", r.getRefId());
            pj.put("title", r.getTitle());
            pj.put("year", r.getYear());
            pj.put("url", r.getUrl());
            pj.put("evidenceFragments", new JSONArray(r.getEvidenceFragments()));
            papers.add(pj);
        }
        j.put("paperEvidence", papers);

        if (rawLlmJson != null && !rawLlmJson.isBlank()) {
            j.put("rawLlmJson", rawLlmJson);
        }
        return j;
    }

    public String toJsonString() {
        return toJsonObject().toJSONString();
    }

    public static final class Segment {
        private final String title;
        private final String overview;
        private final List<Claim> claims;

        public Segment(String title, String overview, List<Claim> claims) {
            this.title = title != null ? title : "";
            this.overview = overview != null ? overview : "";
            this.claims = claims != null ? Collections.unmodifiableList(claims) : List.of();
        }

        public String getTitle() {
            return title;
        }

        public String getOverview() {
            return overview;
        }

        public List<Claim> getClaims() {
            return claims;
        }
    }

    public static final class Claim {
        private final String text;
        private final List<String> refIds;
        private final String quote;

        public Claim(String text, List<String> refIds, String quote) {
            this.text = text != null ? text : "";
            this.refIds = refIds != null ? List.copyOf(refIds) : List.of();
            this.quote = quote;
        }

        public String getText() {
            return text;
        }

        public List<String> getRefIds() {
            return refIds;
        }

        public String getQuote() {
            return quote;
        }
    }

    public static final class TermDefinition {
        private final String term;
        private final String definition;
        private final List<String> refIds;
        private final String quote;

        public TermDefinition(String term, String definition, List<String> refIds, String quote) {
            this.term = term != null ? term : "";
            this.definition = definition != null ? definition : "";
            this.refIds = refIds != null ? List.copyOf(refIds) : List.of();
            this.quote = quote;
        }

        public String getTerm() {
            return term;
        }

        public String getDefinition() {
            return definition;
        }

        public List<String> getRefIds() {
            return refIds;
        }

        public String getQuote() {
            return quote;
        }
    }
}
