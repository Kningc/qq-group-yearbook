"""Function words and fillers that say nothing about a topic (all lowercase).

A group can bring any of these back by adding a `merge` rule for it.
"""

from __future__ import annotations

import regex

_CHINESE = """
的 了 是 在 我 你 他 她 它 们 这 那 个 一 不 没 有 就 都 也 还 很 把 被 让 给 到 去 来 说 看 想
要 会 能 上 下 里 中 和 与 跟 对 为 以 着 过 啊 呢 吧 吗 嘛 哦 嗯 噢 呀 哇 啦 嘞 呗 哈 哈哈
哈哈哈

我们 你们 他们 她们 它们 咱们 咱俩 大家 自己 自身 本人 别人 人家 其他 其它 其余 其中 有人 有些
某些 某个 每个 每次 每天 各种 各个 各自 彼此 这个 那个 这些 那些 这种 那种 这样 那样 这么 那么
这里 那里 这边 那边 这儿 那儿 哪里 哪儿 哪个 哪些 这次 那次 这时 那时 这会儿 这是 那是 这不 这就
那就 这也 那也 这都 那都 别的 什么 什么样 怎么 怎么样 怎样 怎么办 为什么 为啥 为何 如何 多少
多久 多么 几乎 有多 干嘛 咋样 谁的

通过 根据 为了 对于 经过 关于 按照 依照 随着 除了 至于 针对 依据 自从 基于 沿着 凭借 由于 趁着
朝着 对着 因为 所以 因此 因而 从而 但是 可是 然而 不过 只是 而且 并且 以及 及其 或者 还是 要么
要是 要不 要不是 如果 假如 除非 除此之外 既然 即使 就算 哪怕 尽管 虽然 虽说 无论 不管 不论 不仅
不但 只要 只有 只能 只会 只好 不如 与其 何况 况且 然后 于是 接着 后来 结果 总之 反正 反而 否则
不然 另外 此外 同时 以便 以免 甚至 何必

已经 曾经 正在 刚刚 刚才 刚好 马上 立刻 突然 忽然 终于 一直 一向 始终 永远 经常 常常 总是 老是
有时 有时候 偶尔 从来 再次 重新 继续 仍然 依然 依旧 居然 竟然 果然 当然 显然 自然 其实 确实 的确
真的 真是 真就 简直 差不多 大概 大约 也许 或许 可能 应该 估计 恐怕 好像 似乎 仿佛 毕竟 究竟 到底
尤其 特别 非常 十分 比较 相当 更加 越来越 最好 至少 起码 最多 完全 直接 逐渐 慢慢 赶紧 赶快 尽量
随便 随时 一定 必须 必然 肯定 绝对 只不过 就是 就是说 也是 都是 不是 是不是 但凡 有的 有的是
本来 原来 原本 主要 基本 基本上 实际 实际上 一般 一般来说 通常 普遍 具体 纯粹 单纯 稍微 略微
顺便 故意 互相 一起 一共 总共 分别 各位 单独 目前 如今 当时

可以 能够 能不能 可不可以 需要 不要 要不要 不能 不会 会不会 不用 不想 不敢 不得 不得不 不行 不对
不好 不了 不到 不起 不动 不住 不完 不出 不过来 不至于 不一定 不太 不再 不止 不只 不少 不同 没有
有没有 没人 没事 没法 没啥 没什么 还有 还没 还要 还能 还会 还得 也有 也不 也没 也能 都不 都没
都有 都在 就要 就能 就会 就不 就没 有点 有点儿 有个 有啥 有什么 知道 不知道 觉得 感觉 认为 以为
发现 希望 看到 看见 看看 看来 看着 看过 想想 想要 听说 说是 说话 来说 说的 说了 告诉 的话 来着
似的 等等 之类 而已 罢了 算了 得了 行了 好了 好的 好吧 好好 好多 好几 很多 太多 更多 许多 不错
可惜 毫无 出来 出去 进来 进去 起来 回来 回去 过来 过去 上来 上去 下来 下去 拿来 弄到 变成 变得
成为 作为 属于 等于 开始 使用 是的 就行 才能 才是 才会 又是 又不 又要 而是

现在 今天 明天 昨天 前天 后天 最近 最后 之前 之后 之间 之中 之一 以前 以后 以来 以上 以下 以内
以外 上面 下面 里面 外面 前面 后面 旁边 中间 时候 小时 分钟 一会 一会儿 一下 一下子 半天 上次
下次 第一 第二 第三 第一次 一样 一切 一边 一旦 一时 左右 部分 大部分 东西 事情 意思 样子 地方
方面 情况 玩意 玩意儿

我要 找个 有无 比如 根本 所有 导致 全是 不够 是否 正好 试试 意味 天天 一个月 半个月
"""

_ENGLISH = """
the and for that this with are was were from have has had not but you your they them his her its
our can will would should could just all any some what when how why who where which there here
then than into out about also only been being does did don isn it is to of in on at as by be or
if so we he she me my do no yes http https www com cn net org
"""

STOPWORDS: frozenset[str] = frozenset((_CHINESE + _ENGLISH).split())

# Counts and pointers such as 一次, 三个, 几天, 这把, 每条.
_MEASURE_RE = regex.compile(
    r"^[一二两三四五六七八九十百千万几半多好每这那哪某]{1,2}"
    r"[个些次天年月点把块种只条位句回下遍件样边头堆场段份张名顿阵番]儿?$"
)


def is_stopword(term: str) -> bool:
    return term in STOPWORDS or _MEASURE_RE.match(term) is not None
