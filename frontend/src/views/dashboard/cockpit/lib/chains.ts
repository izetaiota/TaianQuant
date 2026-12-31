// 产业链静态配置
// 股票行情/关联板块/热点新闻均为运行时实时获取（quoteHub / /boards / /news）
export interface ChainStock {
  code: string
  name: string
  tag?: string
}

export interface ChainSegment {
  name: string
  desc: string
  stocks: ChainStock[]
  query?: string
}

export interface Chain {
  id: string
  name: string
  icon: string
  segments: ChainSegment[]
  tech: string[]
  keywords: string[]
}

export const CHAINS: Chain[] = [
  {
    id: 'llm',
    name: '大模型',
    icon: '◉',
    segments: [
      {
        name: '上游 · 算力基座',
        desc: 'GPU/AI芯片 · 光模块/服务器 · 算力基础设施',
        stocks: [
          { code: 'sh688041', name: '海光信息', tag: '国产DCU/GPU' },
          { code: 'sh688256', name: '寒武纪', tag: 'AI ASIC' },
          { code: 'sh603019', name: '中科曙光', tag: 'AI算力' },
          { code: 'sz000977', name: '浪潮信息', tag: '服务器龙头' },
          { code: 'sz000938', name: '紫光股份', tag: '算力网络' },
          { code: 'sh600845', name: '宝信软件', tag: '算力IDC' },
          { code: 'sz300308', name: '中际旭创', tag: '光模块龙头' },
          { code: 'sh601138', name: '工业富联', tag: 'AI服务器' },
        ],
        query: '算力硬件',
      },
      {
        name: '中游 · 模型与平台',
        desc: '大模型训练/推理 · AI平台 · 数据服务',
        stocks: [
          { code: 'sz002230', name: '科大讯飞', tag: '星火大模型' },
          { code: 'sh601360', name: '三六零', tag: '360智脑' },
          { code: 'sz300418', name: '昆仑万维', tag: '天工大模型' },
          { code: 'sh688111', name: '金山办公', tag: 'AI办公' },
          { code: 'sz300229', name: '拓尔思', tag: 'AI/大数据' },
        ],
        query: '大模型',
      },
      {
        name: '下游 · Agent与应用',
        desc: 'AI Agent · 行业解决方案 · 多模态应用',
        stocks: [
          { code: 'sz300624', name: '万兴科技', tag: 'AI创意' },
          { code: 'sz300496', name: '中科创达', tag: 'AI OS' },
          { code: 'sh688088', name: '虹软科技', tag: '视觉AI' },
          { code: 'sh688327', name: '云从科技', tag: '人机协同' },
          { code: 'sz002362', name: '汉王科技', tag: 'AI交互' },
        ],
        query: 'AI应用',
      },
    ],
    tech: ['MoE 混合专家', '千亿参数训练', '多模态融合', 'Agent 框架', 'RAG 检索增强', '端侧推理'],
    keywords: ['大模型', 'AI', '人工智能', 'GPT', 'Transformer', '多模态', '算力', 'GPU', 'Agent', '智能体', '训练', '推理'],
  },
  {
    id: 'embodied',
    name: '具身智能',
    icon: '◎',
    segments: [
      {
        name: '上游 · 核心零部件与材料',
        desc: '减速器/丝杠 · 灵巧手/电机 · PEEK轻量化材料',
        stocks: [
          { code: 'sh688017', name: '绿的谐波', tag: '谐波减速器' },
          { code: 'sz002472', name: '双环传动', tag: '减速器/齿轮' },
          { code: 'sz002896', name: '中大力德', tag: '减速器' },
          { code: 'sh603667', name: '五洲新春', tag: '丝杠轴承' },
          { code: 'sh601100', name: '恒立液压', tag: '滚柱丝杠' },
          { code: 'sz300580', name: '贝斯特', tag: '滚柱丝杠' },
          { code: 'sh603728', name: '鸣志电器', tag: '灵巧手/电机' },
          { code: 'sz002527', name: '新时达', tag: '灵巧手/控制' },
          { code: 'sh688716', name: '中研股份', tag: 'PEEK材料' },
          { code: 'sh600143', name: '金发科技', tag: 'PEEK材料' },
          { code: 'sz002886', name: '沃特股份', tag: 'PEEK材料' },
        ],
        query: '减速器',
      },
      {
        name: '中游 · 整机与执行器',
        desc: '机器人本体 · 执行器总成 · 伺服系统',
        stocks: [
          { code: 'sz002747', name: '埃斯顿', tag: '工业机器人' },
          { code: 'sz300124', name: '汇川技术', tag: '伺服系统' },
          { code: 'sz002050', name: '三花智控', tag: '执行器' },
          { code: 'sh601689', name: '拓普集团', tag: '线性执行器' },
          { code: 'sz300660', name: '江苏雷利', tag: '微特电机' },
        ],
        query: '伺服系统',
      },
      {
        name: '下游 · 大脑与精密结构',
        desc: '具身大模型 · 人形/结构件 · 场景集成',
        stocks: [
          { code: 'sz300115', name: '长盈精密', tag: '精密结构件' },
          { code: 'sz300024', name: '机器人', tag: '新松机器人' },
          { code: 'sh603666', name: '亿嘉和', tag: '特种机器人' },
          { code: 'sh689009', name: '九号公司', tag: '移动机器人' },
          { code: 'sh688169', name: '石头科技', tag: '服务机器人' },
        ],
        query: '人形机器人',
      },
    ],
    tech: ['人形机器人', '谐波减速器', '行星滚柱丝杠', '灵巧手', '具身智能大模型', '六维力传感', 'Sim-to-Real'],
    keywords: ['具身智能', '人形机器人', '减速器', '丝杠', '灵巧手', 'Optimus', 'Figure', '伺服', '传感器'],
  },
  {
    id: 'semi',
    name: '半导体',
    icon: '◈',
    segments: [
      {
        name: '上游 · 设备与材料',
        desc: '刻蚀/测试设备 · 硅片/靶材/光刻胶',
        stocks: [
          { code: 'sz002371', name: '北方华创', tag: '设备龙头' },
          { code: 'sh688012', name: '中微公司', tag: '刻蚀设备' },
          { code: 'sz300666', name: '江丰电子', tag: '溅射靶材' },
          { code: 'sz002409', name: '雅克科技', tag: '电子材料' },
          { code: 'sz300604', name: '长川科技', tag: '测试设备' },
          { code: 'sh688126', name: '沪硅产业', tag: '大硅片' },
        ],
        query: '半导体设备',
      },
      {
        name: '中游 · 制造与先进封装',
        desc: '晶圆代工 · 先进封测',
        stocks: [
          { code: 'sh688981', name: '中芯国际', tag: '代工龙头' },
          { code: 'sh688347', name: '华虹公司', tag: '特色工艺' },
          { code: 'sh600584', name: '长电科技', tag: '先进封装' },
          { code: 'sz002156', name: '通富微电', tag: '先进封装' },
          { code: 'sz002185', name: '华天科技', tag: '封装测试' },
          { code: 'sz000021', name: '深科技', tag: '存储封测' },
        ],
        query: '先进封装',
      },
      {
        name: '下游 · 芯片设计',
        desc: 'CIS/内存接口 · MCU/设计四核心',
        stocks: [
          { code: 'sh603501', name: '豪威集团', tag: 'CIS图像' },
          { code: 'sz300782', name: '卓胜微', tag: '射频前端' },
          { code: 'sh603986', name: '兆易创新', tag: '存储/MCU' },
          { code: 'sh688256', name: '寒武纪', tag: 'AI芯片' },
          { code: 'sh688008', name: '澜起科技', tag: '内存接口' },
        ],
        query: '芯片设计',
      },
    ],
    tech: ['EUV光刻', '先进封装 Chiplet', 'HBM 高带宽存储', 'SiC/GaN 第三代半导体', 'EDA 国产化', 'RISC-V'],
    keywords: ['半导体', '芯片', '晶圆', '光刻', '存储', '封测', '中芯', '台积电', 'EDA', '先进封装', '碳化硅', '氮化镓'],
  },
  {
    id: 'newenergy',
    name: '新能源',
    icon: '◍',
    segments: [
      {
        name: '上游 · 资源材料与BC电池',
        desc: '锂/钴资源 · 硅料/硅片 · BC电池核心',
        stocks: [
          { code: 'sz002466', name: '天齐锂业', tag: '锂矿' },
          { code: 'sz002460', name: '赣锋锂业', tag: '锂盐' },
          { code: 'sh600438', name: '通威股份', tag: '硅料/电池' },
          { code: 'sh600732', name: '爱旭股份', tag: 'BC电池' },
          { code: 'sz002865', name: '钧达股份', tag: 'N型/BC电池' },
          { code: 'sh601012', name: '隆基绿能', tag: 'BC组件龙头' },
        ],
        query: 'BC电池',
      },
      {
        name: '中游 · 电池与电力设备',
        desc: '动力/储能电池 · 逆变器 · 风机 · 氢能',
        stocks: [
          { code: 'sz300750', name: '宁德时代', tag: '电池龙头' },
          { code: 'sz002594', name: '比亚迪', tag: '垂直整合' },
          { code: 'sz300014', name: '亿纬锂能', tag: '动力/储能' },
          { code: 'sz300274', name: '阳光电源', tag: '逆变器龙头' },
          { code: 'sz002202', name: '金风科技', tag: '风电龙头' },
        ],
        query: '动力电池',
      },
      {
        name: '下游 · 运营与整车',
        desc: '新能源整车 · 充电/换电 · 电站运营',
        stocks: [
          { code: 'sz000625', name: '长安汽车', tag: '自主品牌' },
          { code: 'sh601127', name: '赛力斯', tag: '智选车' },
          { code: 'sz300001', name: '特锐德', tag: '充电网' },
          { code: 'sh600905', name: '三峡能源', tag: '新能源运营' },
          { code: 'sh600406', name: '国电南瑞', tag: '电网自动化' },
        ],
        query: '新能源整车',
      },
    ],
    tech: ['固态电池', '钙钛矿光伏', '800V高压平台', '城市NOA智驾', 'V2G车网互动', '氢燃料电池'],
    keywords: ['新能源', '光伏', '风电', '锂电', '储能', '电池', '充电', '宁德', '比亚迪', '电动车', '逆变器', '氢能'],
  },
  {
    id: 'pharma',
    name: '创新药',
    icon: '◬',
    segments: [
      {
        name: '上游 · CXO与原料',
        desc: '研发外包 · 原料药',
        stocks: [
          { code: 'sh603259', name: '药明康德', tag: 'CXO龙头' },
          { code: 'sz300347', name: '泰格医药', tag: '临床CRO' },
          { code: 'sz002821', name: '凯莱英', tag: 'CDMO' },
          { code: 'sh603127', name: '昭衍新药', tag: '安评CRO' },
          { code: 'sz300759', name: '康龙化成', tag: '一体化CXO' },
        ],
        query: 'CXO',
      },
      {
        name: '中游 · 创新药企',
        desc: '创新管线 · 国际化',
        stocks: [
          { code: 'sh600276', name: '恒瑞医药', tag: '创新药龙头' },
          { code: 'sh688235', name: '百济神州', tag: '国际化标杆' },
          { code: 'hk01801', name: '信达生物', tag: 'PD-1/双抗' },
          { code: 'sz002422', name: '科伦药业', tag: 'ADC管线' },
          { code: 'sh688266', name: '泽璟制药', tag: '小分子新药' },
        ],
        query: '创新药',
      },
      {
        name: '下游 · 商业化与流通',
        desc: '疫苗/流通 · 药房零售',
        stocks: [
          { code: 'sz300122', name: '智飞生物', tag: '疫苗代理' },
          { code: 'sh601607', name: '上海医药', tag: '工商业一体' },
          { code: 'sz000028', name: '国药一致', tag: '医药流通' },
          { code: 'sh603939', name: '益丰药房', tag: '连锁药房' },
          { code: 'sh600998', name: '九州通', tag: '医药流通' },
        ],
        query: '疫苗',
      },
    ],
    tech: ['ADC 偶联药物', 'GLP-1 减重', '双特异性抗体', '细胞基因治疗 CGT', 'License-out 出海', 'AI 制药'],
    keywords: ['创新药', '医药', '药明', '恒瑞', 'ADC', 'GLP', '疫苗', '临床', 'License', 'CXO', '靶点', '双抗'],
  },
  {
    id: 'newindustrial',
    name: '新型工业化',
    icon: '▣',
    segments: [
      {
        name: '上游 · 工业软件与控制',
        desc: 'DCS/PLC · 工业软件/CAX · 工业操作系统',
        stocks: [
          { code: 'sh688777', name: '中控技术', tag: 'DCS龙头' },
          { code: 'sh600845', name: '宝信软件', tag: '工业软件' },
          { code: 'sh600588', name: '用友网络', tag: '工业互联网' },
          { code: 'sh603859', name: '能科科技', tag: '工业数字化' },
          { code: 'sz300687', name: '赛意信息', tag: '智能制造' },
        ],
        query: '工业软件',
      },
      {
        name: '中游 · 智能制造装备',
        desc: '工业机器人 · 数控机床 · 自动化产线',
        stocks: [
          { code: 'sz300124', name: '汇川技术', tag: '工业自动化' },
          { code: 'sz002747', name: '埃斯顿', tag: '工业机器人' },
          { code: 'sz300450', name: '先导智能', tag: '锂电设备' },
          { code: 'sz300724', name: '捷佳伟创', tag: '光伏设备' },
          { code: 'sz002595', name: '豪迈科技', tag: '精密加工' },
        ],
        query: '工业机器人',
      },
      {
        name: '下游 · 数字化与互联',
        desc: '工业互联网平台 · 数字孪生 · 智慧工厂',
        stocks: [
          { code: 'sh601138', name: '工业富联', tag: '工业互联网' },
          { code: 'sz300166', name: '东方国信', tag: '工业大数据' },
          { code: 'sz300378', name: '鼎捷软件', tag: '智能制造' },
          { code: 'sh688568', name: '中科星图', tag: '数字孪生' },
          { code: 'sz002230', name: '科大讯飞', tag: '工业AI' },
        ],
        query: '工业互联网',
      },
    ],
    tech: ['工业互联网', '数字孪生', 'AI质检', '柔性制造', '工业大模型', '边缘计算'],
    keywords: ['新型工业化', '工业互联网', '智能制造', '工业4.0', '工业软件', '自动化', '机器人', '数字孪生', '柔性制造'],
  },
  {
    id: 'digitalgov',
    name: '数字政府',
    icon: '◆',
    segments: [
      {
        name: '上游 · 云网与安全',
        desc: '政务云 · 网络安全 · 信创基础设施',
        stocks: [
          { code: 'sz002368', name: '太极股份', tag: '政务云' },
          { code: 'sz300454', name: '深信服', tag: '网络安全' },
          { code: 'sz002439', name: '启明星辰', tag: '安全' },
          { code: 'sh600536', name: '中国软件', tag: '国产OS' },
          { code: 'sh603019', name: '中科曙光', tag: '政务算力' },
        ],
        query: '政务云',
      },
      {
        name: '中游 · 平台与数据',
        desc: '数字政务平台 · 数据治理 · 一网通办',
        stocks: [
          { code: 'sz000938', name: '紫光股份', tag: '政务数字化' },
          { code: 'sz300075', name: '数字政通', tag: '数字城管' },
          { code: 'sz300525', name: '博思软件', tag: '财政信息化' },
          { code: 'sh603636', name: '南威软件', tag: '数字政务' },
          { code: 'sz300212', name: '易华录', tag: '数据湖' },
        ],
        query: '数字政务',
      },
      {
        name: '下游 · 智慧场景',
        desc: '智慧城市 · 智慧交通 · 智慧安防',
        stocks: [
          { code: 'sz002415', name: '海康威视', tag: '安防/智慧城市' },
          { code: 'sz002236', name: '大华股份', tag: '智慧城市' },
          { code: 'sz300188', name: '美亚柏科', tag: '电子取证' },
          { code: 'sh600728', name: '佳都科技', tag: '智慧交通' },
          { code: 'sz002152', name: '广电运通', tag: '数字政务终端' },
        ],
        query: '智慧城市',
      },
    ],
    tech: ['政务大模型', '一网通办', '城市大脑', '数据要素', '隐私计算', '信创替代'],
    keywords: ['数字政府', '政务', '智慧城市', '信创', '数据要素', '网络安全', '一网通办', '城市大脑', '云'],
  },
  {
    id: 'smartmed',
    name: '智慧医疗',
    icon: '♢',
    segments: [
      {
        name: '上游 · 医疗信息化',
        desc: 'HIS/EMR · 医院信息系统 · 医疗大数据',
        stocks: [
          { code: 'sz300253', name: '卫宁健康', tag: '医疗IT龙头' },
          { code: 'sz300451', name: '创业慧康', tag: '医疗信息化' },
          { code: 'sh600718', name: '东软集团', tag: '医疗IT/HIS' },
          { code: 'sz300168', name: '万达信息', tag: '智慧医疗' },
          { code: 'sz300078', name: '思创医惠', tag: '医疗物联网' },
        ],
        query: '医疗信息化',
      },
      {
        name: '中游 · AI医疗与设备',
        desc: 'AI诊断 · 高端影像设备 · 基因测序 · 第三方检验',
        stocks: [
          { code: 'sh688271', name: '联影医疗', tag: '高端影像' },
          { code: 'sz300760', name: '迈瑞医疗', tag: '医疗设备龙头' },
          { code: 'sh603882', name: '金域医学', tag: '第三方检验' },
          { code: 'sz300244', name: '迪安诊断', tag: '诊断服务' },
          { code: 'sz300676', name: '华大基因', tag: '基因测序' },
        ],
        query: 'AI医疗',
      },
      {
        name: '下游 · 互联网与健康管理',
        desc: '互联网医院 · 远程医疗 · 健康管理',
        stocks: [
          { code: 'sz002603', name: '以岭药业', tag: '中药/互联网' },
          { code: 'sz002044', name: '美年健康', tag: '体检/健康管理' },
          { code: 'sz002223', name: '鱼跃医疗', tag: '家用医疗' },
          { code: 'sz300146', name: '汤臣倍健', tag: '营养健康' },
          { code: 'sh600998', name: '九州通', tag: '医药供应链' },
        ],
        query: '互联网医疗',
      },
    ],
    tech: ['AI辅助诊断', '医疗大模型', '数字病理', '远程手术', '可穿戴健康监测', '医疗数据要素'],
    keywords: ['智慧医疗', '医疗信息化', 'AI医疗', '互联网医疗', '远程医疗', '健康管理', 'HIS', '影像', '基因'],
  },
  {
    id: 'cpo_liquid',
    name: 'CPO与液冷铜缆',
    icon: '◇',
    segments: [
      {
        name: '上游 · 光纤与铜缆高速连接',
        desc: '高速铜缆 · 特种光纤 · 连接器',
        stocks: [
          { code: 'sz002897', name: '意华股份', tag: '高速连接器' },
          { code: 'sh688629', name: '华丰科技', tag: '高速铜缆' },
          { code: 'sz300476', name: '胜宏科技', tag: '算力PCB' },
          { code: 'sh601869', name: '长飞光纤', tag: '光纤龙头' },
          { code: 'sh600487', name: '亨通光电', tag: '光通信' },
          { code: 'sh600522', name: '中天科技', tag: '海缆/光纤' },
        ],
        query: '高速铜缆',
      },
      {
        name: '中游 · CPO光模块',
        desc: '800G/1.6T光模块 · 光引擎/硅光',
        stocks: [
          { code: 'sz300308', name: '中际旭创', tag: 'CPO三皇' },
          { code: 'sz300502', name: '新易盛', tag: 'CPO三皇' },
          { code: 'sz300394', name: '天孚通信', tag: '光引擎' },
        ],
        query: 'CPO',
      },
      {
        name: '下游 · 液冷服务器散热',
        desc: '冷板/浸没式液冷 · 数据中心温控',
        stocks: [
          { code: 'sz002837', name: '英维克', tag: '液冷龙头' },
          { code: 'sz301018', name: '申菱环境', tag: '数据中心温控' },
          { code: 'sz300499', name: '高澜股份', tag: '液冷散热' },
          { code: 'sz000977', name: '浪潮信息', tag: '液冷整机' },
        ],
        query: '液冷服务器',
      },
    ],
    tech: ['1.6T光模块', '硅光技术', '铜缆背板互联', '冷板式液冷', '空芯光纤', '低功耗互连'],
    keywords: ['CPO', '光模块', '铜缆', '高速连接', '液冷', '光纤', '中际旭创', '新易盛', '天孚通信'],
  },
  {
    id: 'semicon_ext',
    name: '存储/光刻/车芯',
    icon: '◈',
    segments: [
      {
        name: '上游 · 光刻机与玻璃基板',
        desc: '直写光刻/陶瓷外壳 · TGV玻璃基板',
        stocks: [
          { code: 'sh600895', name: '张江高科', tag: '光刻产业' },
          { code: 'sh688630', name: '芯碁微装', tag: '直写光刻' },
          { code: 'sz003031', name: '中瓷电子', tag: '电子陶瓷' },
          { code: 'sh600707', name: '彩虹股份', tag: '玻璃基板' },
          { code: 'sh603773', name: '沃格光电', tag: 'TGV玻璃基板' },
          { code: 'sh600552', name: '凯盛科技', tag: '显示玻璃' },
        ],
        query: '光刻机',
      },
      {
        name: '中游 · 存储芯片',
        desc: 'NOR/NAND模组 · 存算主控',
        stocks: [
          { code: 'sh603986', name: '兆易创新', tag: '存储/MCU' },
          { code: 'sh688525', name: '佰维存储', tag: '存储封装' },
          { code: 'sz301308', name: '江波龙', tag: '存储模组' },
          { code: 'sz001309', name: '德明利', tag: '存储主控' },
          { code: 'sz300042', name: '朗科科技', tag: '闪存存储' },
        ],
        query: '存储芯片',
      },
      {
        name: '下游 · 三代半与汽车芯片',
        desc: 'SiC/IGBT功率 · 车规级SoC/模拟',
        stocks: [
          { code: 'sh600703', name: '三安光电', tag: 'SiC衬底' },
          { code: 'sh688396', name: '华润微', tag: '功率半导体' },
          { code: 'sh603290', name: '斯达半导', tag: 'IGBT龙头' },
          { code: 'sz300373', name: '扬杰科技', tag: '功率器件' },
          { code: 'sz300223', name: '君正股份', tag: '车规芯片' },
          { code: 'sz002049', name: '紫光国微', tag: '特种/车芯' },
          { code: 'sh688052', name: '纳芯微', tag: '车规模拟' },
          { code: 'sh688262', name: '国芯科技', tag: '汽车MCU' },
        ],
        query: '汽车芯片',
      },
    ],
    tech: ['TGV玻璃基板', '直写光刻', 'HBM/LPDDR5X', '碳化硅SiC', '车规级MCU', '域控制器芯片'],
    keywords: ['光刻机', '玻璃基板', '存储芯片', '第三代半导体', '碳化硅', '汽车芯片', '车规'],
  },
  {
    id: 'aerospace_lowalt',
    name: '商业航天与低空',
    icon: '△',
    segments: [
      {
        name: '上游 · 宇航芯片与动力执行',
        desc: '航天电子器件 · 低空动力与部件',
        stocks: [
          { code: 'sh600879', name: '航天电子', tag: '航天测控' },
          { code: 'sz300053', name: '航宇微', tag: '宇航芯片' },
          { code: 'sz000887', name: '中鼎股份', tag: '低空热管理' },
        ],
        query: '航天电子',
      },
      {
        name: '中游 · 卫星制造与eVTOL整机',
        desc: '低轨卫星 · 飞行汽车整机/动力',
        stocks: [
          { code: 'sh600118', name: '中国卫星', tag: '卫星制造' },
          { code: 'sz002085', name: '万丰奥威', tag: '飞行汽车' },
          { code: 'sz001696', name: '宗申动力', tag: '航空活塞动力' },
        ],
        query: '飞行汽车',
      },
      {
        name: '下游 · 卫星运营与低空服务',
        desc: '卫星高通量通信 · 空天地一体网络',
        stocks: [
          { code: 'sh601698', name: '中国卫通', tag: '卫星运营' },
        ],
        query: '商业航天',
      },
    ],
    tech: ['可回收火箭', '千帆/GW低轨星座', '手机直连卫星', 'eVTOL电动垂直起降', '低空空管系统'],
    keywords: ['商业航天', '卫星', '低空经济', '飞行汽车', 'eVTOL', '火箭'],
  },
  {
    id: 'fusion',
    name: '可控核聚变',
    icon: '◎',
    segments: [
      {
        name: '上游 · 高温超导与耐高温材料',
        desc: '超导线材 · 第一壁钨铜偏滤器',
        stocks: [
          { code: 'sh688122', name: '西部超导', tag: '超导线材' },
          { code: 'sz000969', name: '安泰科技', tag: '偏滤器/钨材料' },
        ],
        query: '可控核聚变',
      },
      {
        name: '中游 · 核心管道与磁体结构',
        desc: '核电精密特种管材与耐蚀材料',
        stocks: [
          { code: 'sz002318', name: '久立特材', tag: '核级特种管' },
        ],
        query: '核聚变材料',
      },
      {
        name: '下游 · 供电线缆与工程配套',
        desc: '聚变实验装置配套线缆',
        stocks: [
          { code: 'sh600973', name: '宝胜股份', tag: '特种电缆' },
        ],
        query: '核聚变电缆',
      },
    ],
    tech: ['托卡马克装置', '高温超导磁体', '第一壁材料', '紧凑型聚变堆', '等离子体控制'],
    keywords: ['可控核聚变', '人造太阳', '超导', '核聚变', '托卡马克'],
  },
  {
    id: 'ai_hw_pcb',
    name: '消费电子与PCB/MLCC',
    icon: '▣',
    segments: [
      {
        name: '上游 · 电子布与MLCC元器件',
        desc: '高端电子玻纤布 · MLCC被动元件',
        stocks: [
          { code: 'sh600176', name: '中国巨石', tag: '玻纤龙头' },
          { code: 'sz301526', name: '国际复材', tag: '电子布' },
          { code: 'sh603256', name: '宏和科技', tag: '超薄电子布' },
          { code: 'sz000636', name: '风华高科', tag: 'MLCC' },
          { code: 'sz002138', name: '顺络电子', tag: '电感/被动元件' },
          { code: 'sz300408', name: '三环集团', tag: '陶瓷基板/MLCC' },
          { code: 'sz300319', name: '麦捷科技', tag: '一体电感' },
        ],
        query: 'MLCC',
      },
      {
        name: '中游 · PCB与果链精密制造',
        desc: 'AI服务器PCB · FPC · 声学/结构件',
        stocks: [
          { code: 'sz002938', name: '鹏鼎控股', tag: 'PCB/FPC龙头' },
          { code: 'sz002384', name: '东山精密', tag: 'PCB/模组' },
          { code: 'sz300476', name: '胜宏科技', tag: 'AI PCB' },
          { code: 'sz002600', name: '领益智造', tag: '功能件/散热' },
          { code: 'sz300433', name: '蓝思科技', tag: '视窗玻璃' },
        ],
        query: 'PCB',
      },
      {
        name: '下游 · 终端整机与AI眼镜',
        desc: '消费电子组装 · AI智能眼镜与光学',
        stocks: [
          { code: 'sz002475', name: '立讯精密', tag: '消费电子/AI眼镜' },
          { code: 'sz002241', name: '歌尔股份', tag: '声学/XR整机' },
          { code: 'sz002273', name: '水晶光电', tag: '光学镜片' },
          { code: 'sz002577', name: '雷柏科技', tag: 'AI外设/眼镜' },
          { code: 'sz300793', name: '佳禾智能', tag: '音频/AI眼镜' },
        ],
        query: 'AI眼镜',
      },
    ],
    tech: ['端侧AI手机/PC', 'AI智能眼镜波导光学', '高频高速CCL/PCB', '超薄Low-Dk电子布', '车规MLCC'],
    keywords: ['消费电子', 'AI眼镜', 'PCB', '电子布', 'MLCC', '立讯', '果链', '端侧AI'],
  },
  {
    id: 'ascend_quantum',
    name: '华为昇腾与量子',
    icon: '◆',
    segments: [
      {
        name: '上游 · 量子通信与网络底座',
        desc: '量子密钥分发 · 量子计算原型与光纤网络',
        stocks: [
          { code: 'sh688027', name: '国盾量子', tag: '量子通信龙头' },
          { code: 'sz000555', name: '神州信息', tag: '量子网络应用' },
          { code: 'sh600487', name: '亨通光电', tag: '量子干线光网' },
        ],
        query: '量子科技',
      },
      {
        name: '中游 · 昇腾硬件与算力底座',
        desc: '昇腾服务器 · AI整机与算力集成',
        stocks: [
          { code: 'sz000628', name: '高新发展', tag: '算力硬件' },
          { code: 'sz002261', name: '拓维信息', tag: '昇腾服务器' },
          { code: 'sz000034', name: '神州数码', tag: '昇腾/鲲鹏' },
        ],
        query: '华为昇腾',
      },
      {
        name: '下游 · 行业软件与国资云生态',
        desc: '政企信创 · 行业大模型落地',
        stocks: [
          { code: 'sz000158', name: '常山北明', tag: '华为生态' },
          { code: 'sh600845', name: '宝信软件', tag: '算力运维' },
        ],
        query: '华为算力',
      },
    ],
    tech: ['昇腾910B/910C算力卡', 'CANN异构计算架构', '量子密钥分发QKD', '超导量子比特'],
    keywords: ['华为昇腾', '昇腾', '鸿蒙', '量子科技', '量子计算', '国盾量子'],
  },
]

export const SEG_STAGES = ['上', '中', '下']
export const SEG_COLORS = ['#38bdf8', '#a78bfa', '#fbbf24']
