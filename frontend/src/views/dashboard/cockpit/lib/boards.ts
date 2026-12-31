// 板块数据适配层
// 腾讯板块两口径：01 行业 / 02 概念。统一打 kind 标签 + 归一名（去 Ⅱ/Ⅲ/空白），
// 供板块热点面板与产业链面板共用匹配/去重规则。
import { api, type Board } from './api'

export type BoardKind = 'industry' | 'concept'

export interface NormBoard extends Board {
  kind: BoardKind
  cname: string
}

export const canonBoardName = (name: string) => name.replace(/[ⅡⅢ\s]/g, '')

export function normalizeBoard(b: Board, kind: BoardKind): NormBoard {
  return { ...b, kind, cname: canonBoardName(b.name) }
}

/** 行业+概念双口径合并（领涨/领跌双向），按 code 去重；同名时行业口径优先 */
export async function unionBoards(n = 40): Promise<NormBoard[]> {
  const [indUp, indDown, conUp, conDown] = await Promise.all([
    api.boards('01', 0, n),
    api.boards('01', 1, n),
    api.boards('02', 0, n),
    api.boards('02', 1, n),
  ])
  const byCode = new Map<string, NormBoard>()
  const push = (list: Board[], kind: BoardKind) => {
    for (const b of list) if (!byCode.has(b.code)) byCode.set(b.code, normalizeBoard(b, kind))
  }
  push(indUp, 'industry')
  push(indDown, 'industry')
  push(conUp, 'concept')
  push(conDown, 'concept')
  const seenName = new Set<string>()
  const out: NormBoard[] = []
  for (const nb of byCode.values()) {
    if (seenName.has(nb.cname)) continue
    seenName.add(nb.cname)
    out.push(nb)
  }
  return out
}
