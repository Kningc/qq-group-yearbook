-- 0008_metric_cache_lexicon_dep.sql
-- Track explicit per-metric `depends_on_lexicon` so lexicon updates ONLY invalidate
-- lexicon-dependent metrics (preserving time.segmentation, social.network base graph, etc.).

ALTER TABLE metric_cache ADD COLUMN depends_on_lexicon INTEGER NOT NULL DEFAULT 0;

UPDATE metric_cache
SET depends_on_lexicon = 1
WHERE metric_id IN (
    'word.overview',
    'word.habit',
    'topic.trends',
    'topic.qa_links',
    'meme.overview',
    'play.behavior_card',
    'person.twin',
    'social.lexical_sim'
);

-- Invalidate superseded 2.1.0 caches whose formulas changed in ADR-001 2.1.1,
-- preserving all L1 metrics and unrelated L2 base-graph/segmentation caches.
DELETE FROM metric_cache
WHERE metric_id IN ('word.habit', 'topic.trends')
  AND algorithm_version = '2.1.0';

CREATE INDEX IF NOT EXISTS idx_metric_cache_group_lexicon
    ON metric_cache(group_id, depends_on_lexicon);
