<script setup lang="ts">
import { PROJECT_PAGE_QR, PROJECT_PAGE_URL, PROJECT_REPO_URL } from "../project";

/** Scanners need four empty modules around the code. */
const QUIET = 4;
const side = PROJECT_PAGE_QR.size + QUIET * 2;
const viewBox = `${-QUIET} ${-QUIET} ${side} ${side}`;
const repoLabel = PROJECT_REPO_URL.replace("https://", "");
</script>

<template>
  <aside class="colophon" aria-label="关于本报告">
    <a class="qr" :href="PROJECT_PAGE_URL" target="_blank" rel="noopener noreferrer">
      <svg :viewBox="viewBox" aria-hidden="true" shape-rendering="crispEdges">
        <path :d="PROJECT_PAGE_QR.path" />
      </svg>
      生成同款报告
    </a>
    <div class="about">
      <p class="name">QQ 群年鉴</p>
      <p>
        开源项目，欢迎 Star 支持<br />
        <a :href="PROJECT_REPO_URL" target="_blank" rel="noopener noreferrer">{{ repoLabel }}</a>
      </p>
      <p class="legal">
        本项目与腾讯及 QQ 无关。统计可能存在误差，仅供娱乐。报告内容由制作者负责，转发前请征得相关成员同意。
      </p>
    </div>
  </aside>
</template>

<style scoped>
/* The last page of the report, set in its own type and colours like the imprint of a book. */
.colophon {
  display: grid;
  grid-template-columns: 112px minmax(0, 1fr);
  align-items: center;
  gap: 24px;
  margin-top: 64px;
  padding-top: 28px;
  border-top: 1px solid var(--border);
  color: var(--muted);
  font-size: 14px;
  line-height: 1.7;
  break-inside: avoid;
}
.qr {
  /* The empty edge of the code blends into the page; the code itself lines up with the text. */
  margin-left: -11px;
  color: var(--ink);
  font-size: 13px;
  text-align: center;
  text-decoration: none;
}
.qr svg {
  display: block;
  width: 100%;
  fill: var(--ink);
}
.about p {
  margin: 0;
}
.about .name {
  color: var(--ink);
  font-family: var(--font-heading);
  font-size: 22px;
  line-height: 1.4;
}
.about a {
  color: var(--accent);
  text-decoration: none;
  overflow-wrap: anywhere;
}
.about a:hover {
  text-decoration: underline;
}
.about .legal {
  margin-top: 10px;
  font-size: 12px;
}
a:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

/* Mirrors the rules of the title page, so the book closes the way it opens. */
[data-theme="yearbook"] .colophon {
  padding: 28px 0;
  border: solid var(--ink);
  border-width: 1px 0 3px;
}
/* Many scanners cannot read a light code on a dark page, so the tile is light instead. */
[data-theme="neon"] .qr {
  margin-left: 0;
}
[data-theme="neon"] .qr svg {
  margin-bottom: 6px;
  border-radius: 6px;
  background: var(--ink);
  fill: var(--bg);
}
[data-theme="neon"] .name {
  color: var(--accent);
}
@container (max-width: 420px) {
  .colophon {
    grid-template-columns: 104px minmax(0, 1fr);
    gap: 16px;
  }
}
/* Lines up with the headings and texts of the chapters above. */
@container (min-width: 820px) {
  [data-theme="editorial"] .colophon {
    grid-template-columns: 220px minmax(0, 1fr);
    gap: 48px;
  }
  [data-theme="editorial"] .qr {
    width: 120px;
  }
}
</style>
