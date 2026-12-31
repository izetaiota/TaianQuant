/**
 * A股K线图大全 — 结构化分类数据
 * 供选股器技术形态快选、详情标注等功能使用
 */

export interface PatternItem {
  label: string   // 中文名称
  value: string   // 英文标识符（API key）
  desc:  string   // 简要说明
  bear?: boolean  // true=看跌信号，默认看涨/中性
}

export interface PatternSubGroup {
  label: string
  items: PatternItem[]
}

export interface PatternCategory {
  title:  string
  icon:   string
  groups: PatternSubGroup[]
}

// ══════════════════════════════════════════════════════════════════════════
// 一、单根K线形态
// ══════════════════════════════════════════════════════════════════════════
export const SINGLE_CANDLE: PatternCategory = {
  title: '单根K线形态',
  icon:  '🕯️',
  groups: [
    {
      label: '强势阳线',
      items: [
        { label: '大阳线',     value: 'big_white',       desc: '实体长度超过前收盘价2%以上，主力强势拉升信号' },
        { label: '光头光脚阳', value: 'marubozu_bull',   desc: '无上下影线，开盘即涨并收在最高价，多头完全掌控' },
        { label: '光头阳线',   value: 'shaven_head',     desc: '无上影线，收在最高价，上方无压力' },
        { label: '光脚阳线',   value: 'shaven_bottom',   desc: '无下影线，开在最低价，下方支撑充分' },
        { label: '跳空阳线',   value: 'gap_up_white',    desc: '开盘高于昨日收盘，整体向上跳空，强势延续' },
      ],
    },
    {
      label: '弱势阴线',
      items: [
        { label: '大阴线',       value: 'big_black',       desc: '实体长度大，空方大幅压制，注意风险', bear: true },
        { label: '光头光脚阴',   value: 'marubozu_bear',   desc: '无上下影线，空头完全掌控', bear: true },
        { label: '跳空阴线',     value: 'gap_down_black',  desc: '开盘低于昨日收盘，恐慌抛售信号', bear: true },
        { label: '吞噬阴线',     value: 'engulf_bear_single', desc: '阴线实体完全包住前根阳线，空方逆转', bear: true },
      ],
    },
    {
      label: '十字线（变盘信号）',
      items: [
        { label: '标准十字星', value: 'doji',           desc: '开收价相同，多空均衡，趋势转折预警' },
        { label: '长腿十字星', value: 'long_leg_doji',  desc: '上下影线均长，市场极度犹豫，大变盘前兆' },
        { label: '蜻蜓十字线', value: 'dragonfly_doji', desc: '无上影线、长下影，低位出现看涨反转' },
        { label: '墓碑十字线', value: 'gravestone_doji',desc: '无下影线、长上影，高位出现看跌反转', bear: true },
        { label: '四价同位',   value: 'four_price_doji',desc: '开高低收完全相同，极度冷清或一字涨停' },
      ],
    },
    {
      label: '锤子类（下影线信号）',
      items: [
        { label: '锤子线',     value: 'hammer',          desc: '下影线是实体2倍以上，低位出现看涨反转信号' },
        { label: '上吊线',     value: 'hanging_man',     desc: '形态同锤子但在高位，看跌反转警告', bear: true },
        { label: '倒锤子线',   value: 'inverted_hammer', desc: '长上影、无下影，低位出现，可能反转向上' },
        { label: '流星线',     value: 'shooting_star',   desc: '长上影、无下影，高位出现，强力看跌', bear: true },
      ],
    },
    {
      label: '特殊形态',
      items: [
        { label: '一字板',   value: 'one_word',     desc: '开收高低四价相同（涨停/跌停），极强/极弱信号' },
        { label: 'T字板',    value: 't_shape',      desc: '有下影无上影且收于最高，午前大跌午后拉回' },
        { label: '纺锤线',   value: 'spinning_top', desc: '小实体、上下影均有，多空胶着，等待方向' },
        { label: '变形锤子', value: 'variant_hammer',desc: '近似锤子形态但比例不标准，低位支撑参考' },
      ],
    },
  ],
}

// ══════════════════════════════════════════════════════════════════════════
// 二、双K线组合形态
// ══════════════════════════════════════════════════════════════════════════
export const DUAL_CANDLE: PatternCategory = {
  title: '双K线组合',
  icon:  '📊',
  groups: [
    {
      label: '看涨组合',
      items: [
        { label: '阳包阴（看涨吞没）', value: 'bullish_engulf',  desc: '阳线实体完全包住前根阴线，强烈反转信号' },
        { label: '刺透形态',           value: 'piercing',        desc: '阴线后阳线收于阴线实体中点以上，反转确认' },
        { label: '平底（看涨镊子）',   value: 'tweezer_bottom',  desc: '两根K线最低价相同，低位双重支撑' },
        { label: '看涨孕线',           value: 'bullish_harami',  desc: '大阴线后小阳线被包于内，止跌整理信号' },
        { label: '分手线（看涨）',     value: 'separating_bull', desc: '阴线后出现同价位开盘阳线，延续看涨' },
      ],
    },
    {
      label: '看跌组合',
      items: [
        { label: '阴包阳（看跌吞没）', value: 'bearish_engulf',   desc: '阴线完全包住前阳线，强烈顶部反转', bear: true },
        { label: '乌云盖顶',           value: 'dark_cloud',       desc: '阳线后阴线收于阳线实体中点以下，顶部确认', bear: true },
        { label: '平顶（看跌镊子）',   value: 'tweezer_top',      desc: '两根K线最高价相同，高位双重压力', bear: true },
        { label: '看跌孕线',           value: 'bearish_harami',   desc: '大阳线后小阴线被包于内，顶部警告', bear: true },
        { label: '分手线（看跌）',     value: 'separating_bear',  desc: '阳线后出现同价位开盘阴线，延续看跌', bear: true },
      ],
    },
  ],
}

// ══════════════════════════════════════════════════════════════════════════
// 三、三根及多根K线组合
// ══════════════════════════════════════════════════════════════════════════
export const MULTI_CANDLE: PatternCategory = {
  title: '三根及多根K线组合',
  icon:  '📈',
  groups: [
    {
      label: '看涨组合',
      items: [
        { label: '红三兵',   value: 'three_soldiers',   desc: '连续三根阳线逐级上升，多头强势进攻信号' },
        { label: '早晨之星', value: 'morning_star',     desc: '阴线—小星线—阳线，低位经典反转组合' },
        { label: '出水芙蓉', value: 'lotus',            desc: '大阳线突破多条均线，一阳穿多线' },
        { label: '三内上升', value: 'three_inside_up',  desc: '孕线后阳线确认，三步反转完成' },
        { label: '上升三法', value: 'rising_three',     desc: '大阳—三小阴—大阳，趋势中段强势整理' },
        { label: '空中楼阁', value: 'tower_bottom',     desc: '低位长阳再跳空高开，强势超跌反弹信号' },
        { label: '三白兵',   value: 'three_white',      desc: '类似红三兵，三根阳线依次创新高' },
      ],
    },
    {
      label: '看跌组合',
      items: [
        { label: '三只乌鸦', value: 'three_crows',      desc: '连续三根阴线逐级下降，空头强势做空信号', bear: true },
        { label: '黄昏之星', value: 'evening_star',     desc: '阳线—小星线—阴线，高位经典反转组合', bear: true },
        { label: '三内下降', value: 'three_inside_down',desc: '孕线后阴线确认，三步顶部反转完成', bear: true },
        { label: '下降三法', value: 'falling_three',    desc: '大阴—三小阳—大阴，趋势中段弱势整理', bear: true },
        { label: '两只乌鸦', value: 'two_crows',        desc: '跳空后连续两阴，高位预警', bear: true },
      ],
    },
  ],
}

// ══════════════════════════════════════════════════════════════════════════
// 四、趋势突破形态
// ══════════════════════════════════════════════════════════════════════════
export const TREND_BREAKOUT: PatternCategory = {
  title: '趋势突破形态',
  icon:  '🚀',
  groups: [
    {
      label: '价格形态突破',
      items: [
        { label: '箱体突破',   value: 'box_break',       desc: '股价在区间内横盘后向上突破压力位，放量更佳' },
        { label: '平台突破',   value: 'platform_break',  desc: '多日平台整理后阳线突破，蓄势待发' },
        { label: '旗形突破',   value: 'flag_break',      desc: '主升浪后形成平行通道整理，再度向上突破' },
        { label: '楔形突破',   value: 'wedge_break',     desc: '收敛楔形整理后突破上边，趋势继续' },
        { label: 'N字突破',    value: 'n_break',         desc: '回调后重新站上前期高点，N字走势确认' },
        { label: '三角收敛',   value: 'triangle_conv',   desc: '高点下移低点上移，收敛后方向选择爆发' },
        { label: '通道突破',   value: 'channel_break',   desc: '突破上升/下降通道压力线，趋势加速' },
      ],
    },
    {
      label: '均线突破',
      items: [
        { label: '均线束发散', value: 'ma_diverge',    desc: '多条均线从聚拢到发散向上排列，趋势启动' },
        { label: '多头排列',   value: 'ma_bull_order', desc: '短中长均线自上而下依次排列，强势上升趋势' },
        { label: '股价突破均线', value: 'price_ma_break', desc: '收盘价站上重要均线（20/60/120日），买入信号' },
      ],
    },
  ],
}

// ══════════════════════════════════════════════════════════════════════════
// 五、反转形态
// ══════════════════════════════════════════════════════════════════════════
export const REVERSAL: PatternCategory = {
  title: '反转形态',
  icon:  '🔄',
  groups: [
    {
      label: '顶部反转（看跌）',
      items: [
        { label: '头肩顶',   value: 'head_shoulders_top', desc: '左肩—头部—右肩，颈线下破确认反转', bear: true },
        { label: 'M头（双顶）', value: 'double_top',      desc: '两次冲高回落，颈线下破后明显下跌', bear: true },
        { label: '三重顶',   value: 'triple_top',         desc: '三次冲高失败，强烈顶部反转信号', bear: true },
        { label: '圆弧顶',   value: 'round_top',          desc: '缓慢弧形顶部，机构缓慢出货形态', bear: true },
        { label: '岛形反转顶', value: 'island_top',       desc: '跳空高开后跳空低开形成孤岛，高位危险', bear: true },
      ],
    },
    {
      label: '底部反转（看涨）',
      items: [
        { label: '头肩底',       value: 'head_shoulders_bot', desc: '左肩—头部—右肩，颈线上破确认反转' },
        { label: 'W底（双底）',  value: 'double_bottom',      desc: '两次探底回升，颈线突破确认' },
        { label: '三重底',       value: 'triple_bottom',      desc: '三次探底，强有力支撑后大幅反弹' },
        { label: '圆弧底',       value: 'round_bottom',       desc: '缓慢弧形底部，机构悄然吸筹' },
        { label: 'V形反转',      value: 'v_reversal',         desc: '急跌后急速拉起，快速强力反转' },
        { label: '岛形反转底',   value: 'island_bottom',      desc: '跳空低开后跳空高开，底部强烈信号' },
        { label: '老鸭头',       value: 'duck_head',          desc: '缩量回调至均线后放量突破，经典启动形态' },
      ],
    },
  ],
}

// ══════════════════════════════════════════════════════════════════════════
// 六、均线系统形态
// ══════════════════════════════════════════════════════════════════════════
export const MOVING_AVERAGE: PatternCategory = {
  title: '均线系统形态',
  icon:  '📉',
  groups: [
    {
      label: '金叉/死叉',
      items: [
        { label: '5/10日金叉',   value: 'ma5_10_golden',  desc: '5日线向上穿越10日线，短线买入信号' },
        { label: '均线金叉',     value: 'ma_golden_cross', desc: '短期均线向上穿越长期均线，趋势转多' },
        { label: '均线死叉',     value: 'ma_dead_cross',   desc: '短期均线向下穿越长期均线，趋势转空', bear: true },
        { label: 'MACD金叉',     value: 'macd_golden',    desc: 'DIF上穿DEA，动量转强' },
        { label: 'MACD死叉',     value: 'macd_dead',      desc: 'DIF下穿DEA，动量转弱', bear: true },
      ],
    },
    {
      label: '葛兰碧八法',
      items: [
        { label: '葛兰碧买一', value: 'granville_buy1', desc: '均线由降转平，股价从下方向上突破均线' },
        { label: '葛兰碧买二', value: 'granville_buy2', desc: '股价跌破均线后迅速回升至均线上方' },
        { label: '葛兰碧买三', value: 'granville_buy3', desc: '股价在均线上方回调接近均线后再度上扬' },
        { label: '葛兰碧买四', value: 'granville_buy4', desc: '股价大幅跌离均线后反弹，超跌反弹机会' },
        { label: '葛兰碧卖一', value: 'granville_sell1', desc: '均线由升转平，股价从上方跌破均线', bear: true },
        { label: '葛兰碧卖二', value: 'granville_sell2', desc: '股价突破均线后迅速回落至均线下方', bear: true },
        { label: '葛兰碧卖三', value: 'granville_sell3', desc: '股价在均线下方反弹接近均线后再度下跌', bear: true },
        { label: '葛兰碧卖四', value: 'granville_sell4', desc: '股价大幅涨离均线后回调，超涨回调风险', bear: true },
      ],
    },
    {
      label: '均线结构',
      items: [
        { label: '多头排列',   value: 'ma_bull_order',   desc: '5<10<20<60<120日均线依次排列，强势趋势' },
        { label: '空头排列',   value: 'ma_bear_order',   desc: '5>10>20>60>120日均线依次倒排，弱势趋势', bear: true },
        { label: '均线粘合',   value: 'ma_compression',  desc: '多条均线汇聚收拢，即将大幅波动' },
        { label: '均线束发散', value: 'ma_diverge',      desc: '多条均线向上展开，趋势加速上行' },
        { label: '股价上穿年线', value: 'price_above_ma250', desc: '收盘站上250日均线，中长期趋势转好' },
      ],
    },
  ],
}

// ══════════════════════════════════════════════════════════════════════════
// 七、量价关系形态
// ══════════════════════════════════════════════════════════════════════════
export const VOLUME_PRICE: PatternCategory = {
  title: '量价关系形态',
  icon:  '📦',
  groups: [
    {
      label: '量价同步（健康信号）',
      items: [
        { label: '量价齐升', value: 'vol_price_up',      desc: '价涨量增，上涨有支撑，趋势延续' },
        { label: '缩量回调', value: 'low_vol_pullback',  desc: '下跌时量能萎缩，表明抛压不重，安全整理' },
        { label: '放量突破', value: 'vol_break_confirm', desc: '放量突破关键位，有效性高' },
        { label: '量增价平', value: 'vol_up_price_flat', desc: '放量但价格横盘，主力筑底或顶部分歧' },
      ],
    },
    {
      label: '量价背离（预警信号）',
      items: [
        { label: '上涨量价背离', value: 'up_vol_div',        desc: '价格创新高但成交量下降，上涨动能衰竭', bear: true },
        { label: '下跌量价背离', value: 'down_vol_div',      desc: '价格创新低但成交量萎缩，下跌动能衰竭（底部信号）' },
        { label: '价跌量增',     value: 'price_down_vol_up', desc: '股价下跌但成交量放大，恐慌性抛盘或主力打压' },
        { label: '价涨量缩',     value: 'price_up_vol_down', desc: '股价上涨但量能不足，拉升缺乏支撑', bear: true },
      ],
    },
    {
      label: '量能极值',
      items: [
        { label: '地量地价', value: 'low_vol_price',   desc: '历史低量低价，市场极度低迷，可能是底部' },
        { label: '天量天价', value: 'high_vol_price',  desc: '历史高量高价，市场极度亢奋，可能是顶部', bear: true },
        { label: '倍量柱',   value: 'double_vol',      desc: '成交量为近期均量2倍以上，异常活跃' },
        { label: '堆量上攻', value: 'vol_stack',       desc: '连续多日量能堆积放大，主力持续进场' },
        { label: '天量回落', value: 'high_vol_drop',   desc: '放出天量后次日回落，短期见顶风险', bear: true },
      ],
    },
  ],
}

// ══════════════════════════════════════════════════════════════════════════
// 八、涨停板形态
// ══════════════════════════════════════════════════════════════════════════
export const LIMIT_UP: PatternCategory = {
  title: '涨停板形态',
  icon:  '🔴',
  groups: [
    {
      label: '首板与连板',
      items: [
        { label: '首板涨停',   value: 'limit_up_1st',  desc: '近期内第一次涨停，看市场情绪与题材' },
        { label: '二板涨停',   value: 'limit_up_2nd',  desc: '连续两日涨停，情绪热度延续' },
        { label: '三板以上',   value: 'limit_up_3rd',  desc: '连板3次及以上，龙头效应，高风险高收益' },
        { label: '连板',       value: 'limit_up_cons', desc: '连续多日涨停，题材热度高，注意高位风险' },
      ],
    },
    {
      label: '板型分类',
      items: [
        { label: '一字板',       value: 'one_word_limit', desc: '全天封死涨停无打开，资金极度看多' },
        { label: 'T字板',        value: 't_limit',        desc: '盘中打开又封回，低吸机会或恐慌信号' },
        { label: '炸板',         value: 'limit_break',    desc: '涨停板被打开且未能封回，警惕主力出货', bear: true },
        { label: '放量换手板',   value: 'vol_limit',      desc: '封板前换手充分，主力借机换手再拉' },
        { label: '缩量涨停',     value: 'low_vol_limit',  desc: '涨停但量能极小，惜售明显，空头回补为主' },
      ],
    },
    {
      label: '特殊涨停',
      items: [
        { label: '地天板',   value: 'ground_sky',    desc: '低开至跌停后反转涨停，极强逆势反转' },
        { label: '反包涨停', value: 'reverse_limit', desc: '大阴线后次日涨停，主力强力护盘或反向操控' },
        { label: '强势开板', value: 'open_limit',    desc: '涨停打开后高位运行，再度封板可能' },
        { label: '尾盘涨停', value: 'late_limit',    desc: '最后几分钟快速封涨停，尾盘资金拉升' },
      ],
    },
  ],
}

// ══════════════════════════════════════════════════════════════════════════
// 九、缺口形态
// ══════════════════════════════════════════════════════════════════════════
export const GAP: PatternCategory = {
  title: '缺口形态',
  icon:  '🕳️',
  groups: [
    {
      label: '向上缺口（看涨）',
      items: [
        { label: '突破缺口',   value: 'break_gap_up',     desc: '价格区间整理后跳空上穿关键阻力，不轻易回补' },
        { label: '中继缺口',   value: 'runaway_gap_up',   desc: '上涨途中跳空，预示涨势中点，动能充足' },
        { label: '衰竭缺口',   value: 'exhaustion_gap_up',desc: '上涨末期的最后跳空，随后可能反转', bear: true },
        { label: '普通缺口',   value: 'common_gap_up',    desc: '日常跳空，技术意义较低，容易回补' },
      ],
    },
    {
      label: '向下缺口（看跌）',
      items: [
        { label: '向下突破缺口', value: 'break_gap_down',      desc: '整理区间下方跳空破位，趋势反转确认', bear: true },
        { label: '向下中继缺口', value: 'runaway_gap_down',    desc: '下跌途中加速跳空，空头动能强劲', bear: true },
        { label: '向下衰竭缺口', value: 'exhaustion_gap_down', desc: '下跌末期跳空，可能接近底部' },
        { label: '岛形顶缺口',   value: 'island_gap_top',      desc: '跳空上涨后跳空回落，形成孤岛，强烈顶部', bear: true },
        { label: '岛形底缺口',   value: 'island_gap_bottom',   desc: '跳空下跌后跳空上涨，形成孤岛，强烈底部' },
      ],
    },
  ],
}

// ══════════════════════════════════════════════════════════════════════════
// 十、整理与强势形态
// ══════════════════════════════════════════════════════════════════════════
export const CONSOLIDATION: PatternCategory = {
  title: '整理与强势持续形态',
  icon:  '💪',
  groups: [
    {
      label: '强势整理',
      items: [
        { label: '主升浪',   value: 'main_wave',        desc: '趋势加速上涨的主要波段，量价配合良好' },
        { label: '高位整理', value: 'high_consol',      desc: '涨幅较大后横盘消化，压力位附近蓄力' },
        { label: '空中加油', value: 'mid_consol',       desc: '上涨途中短暂缩量整理后继续上攻' },
        { label: '平台整理', value: 'platform_consol',  desc: '价格在某区间横向运行积蓄能量' },
        { label: '旗形整理', value: 'flag_consol',      desc: '急涨后形成小幅平行通道回调，延续上涨' },
        { label: '楔形整理', value: 'wedge_consol',     desc: '上涨后收敛三角形调整，多为继续上行' },
      ],
    },
    {
      label: '动量因子',
      items: [
        { label: '20日新高',  value: 'high_20d',   desc: '收盘价为近20个交易日最高价' },
        { label: '60日新高',  value: 'high_60d',   desc: '收盘价为近60个交易日最高价（季度新高）' },
        { label: '120日新高', value: 'high_120d',  desc: '收盘价为近120个交易日最高价（半年新高）' },
        { label: '年内新高',  value: 'high_ytd',   desc: '收盘价为年初至今最高价' },
        { label: '连涨3日',   value: 'up_3d',      desc: '连续3个交易日收盘价上涨' },
        { label: '连涨5日',   value: 'up_5d',      desc: '连续5个交易日收盘价上涨，强势趋势确认' },
      ],
    },
  ],
}

// ══════════════════════════════════════════════════════════════════════════
// 汇总：全部分类（用于选股器侧栏展示）
// ══════════════════════════════════════════════════════════════════════════
export const ALL_PATTERN_CATEGORIES: PatternCategory[] = [
  SINGLE_CANDLE,
  DUAL_CANDLE,
  MULTI_CANDLE,
  TREND_BREAKOUT,
  REVERSAL,
  MOVING_AVERAGE,
  VOLUME_PRICE,
  LIMIT_UP,
  GAP,
  CONSOLIDATION,
]

/**
 * 扁平化所有形态（方便搜索/过滤）
 */
export const ALL_PATTERNS: (PatternItem & { category: string; group: string })[] = (() => {
  const result: (PatternItem & { category: string; group: string })[] = []
  for (const cat of ALL_PATTERN_CATEGORIES) {
    for (const grp of cat.groups) {
      for (const item of grp.items) {
        result.push({ ...item, category: cat.title, group: grp.label })
      }
    }
  }
  return result
})()

/**
 * 选股器"技术形态快选"精简版（仅保留可量化的常用形态）
 */
export const SCREENER_TECH_GROUPS = [
  {
    label: '动量因子',
    items: CONSOLIDATION.groups.find(g => g.label === '动量因子')!.items,
  },
  {
    label: '量价形态',
    items: [
      ...VOLUME_PRICE.groups.find(g => g.label === '量价同步（健康信号）')!.items,
      ...VOLUME_PRICE.groups.find(g => g.label === '量价背离（预警信号）')!.items,
      ...VOLUME_PRICE.groups.find(g => g.label === '量能极值')!.items,
    ],
  },
  {
    label: '趋势突破',
    items: TREND_BREAKOUT.groups.find(g => g.label === '价格形态突破')!.items,
  },
  {
    label: '反转结构',
    items: REVERSAL.groups.find(g => g.label === '底部反转（看涨）')!.items,
  },
  {
    label: '均线信号',
    items: MOVING_AVERAGE.groups.find(g => g.label === '金叉/死叉')!.items,
  },
  {
    label: '涨停形态',
    items: [
      ...LIMIT_UP.groups.find(g => g.label === '首板与连板')!.items,
      ...LIMIT_UP.groups.find(g => g.label === '板型分类')!.items,
      ...LIMIT_UP.groups.find(g => g.label === '特殊涨停')!.items,
    ],
  },
  {
    label: '缺口形态',
    items: GAP.groups.find(g => g.label === '向上缺口（看涨）')!.items,
  },
  {
    label: '组合K线',
    items: [
      ...MULTI_CANDLE.groups.find(g => g.label === '看涨组合')!.items,
    ],
  },
]
