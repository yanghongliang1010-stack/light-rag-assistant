/** Public synthetic fixtures for the retail overview. Never used as an API-error fallback. */
export const OVERVIEW_FIXTURE = {
  period: 'month',
  welcome: { title: '本月经营表现', description: '每一份增长，都值得被看见。', amount: 168500, targetRate: 58 },
  metrics: [
    { id: 'orders', label: '总订单', value: 248000, format: 'compact', change: 24, color: 'blue', icon: 'cart', trend: [34,47,36,25,15,35,27,50,33,21,30] },
    { id: 'sales', label: '总销售额', value: 47600, format: 'currencyCompact', change: 14, color: 'lime', icon: 'cart', trend: [36,30,47,36,26,19,29,22,34,27,44,50,29,35] },
    { id: 'visits', label: '总访问量', value: 189000, format: 'compact', change: -3.5, color: 'cyan', icon: 'cart', trend: [32,30,49,17,23,19,48,31,18,57,42,26,24,30] },
    { id: 'conversion', label: '转化率', value: 24.6, format: 'percent', change: 18, color: 'amber', icon: 'cart', type: 'bar', trend: [33,41,33,26,22,33,45,33,45] },
  ],
  growth: { rate: 36.7, change: 34.5, clicks: 5302, clickTarget:8400, engagement: 6850, engagementTarget:9200, values: [0,89,42,79,23,32,82,15,76,7,69,0] },
  salesViews: { labels: ['1月','2月','3月','4月','5月','6月','7月','8月','9月','10月'], sales: [140,900,30,900,160,580,1000,910,420,125], views: [170,570,800,855,900,620,160,415,400,455] },
  reach: { value: 1997, change: 13.7, progress: 57 },
  profit: { amount: 15700, change: 12.5, values: [84,63,53,28,69,37,84,37,74,54,84,37] },
  budget: { planned: 108020, spent: 84256, currency: 'CNY' },
};

export const ORDER_FIXTURES = [
  ['ORD-260101','官网商城','globe','blue','轻量通勤双肩包','周女士',5897,'paid',11],
  ['ORD-260102','小程序商城','phone','cyan','无线降噪耳机','林先生',5864,'unpaid',11],
  ['ORD-260103','天猫旗舰店','bag','violet','轻量跑步鞋','陈女士',4587,'paid',10],
  ['ORD-260104','抖音商城','play','lime','便携咖啡杯','王先生',4587,'paid',10],
  ['ORD-260105','企微订单','chat','amber','桌面收纳套装','杨女士',5864,'unpaid',9],
  ['ORD-260106','线下零售','store','pink','全棉基础衬衫','李先生',8794,'paid',9],
  ['ORD-260107','官网商城','globe','blue','旅行收纳包','孙女士',1299,'paid',8],
  ['ORD-260108','小程序商城','phone','cyan','蓝牙便携音箱','吴先生',2680,'unpaid',8],
  ['ORD-260109','天猫旗舰店','bag','violet','运动保温水杯','郑先生',3690,'paid',7],
  ['ORD-260110','抖音商城','play','lime','防晒运动帽','何女士',1880,'cancelled',7],
  ['ORD-260111','企微订单','chat','amber','桌面照明灯','朱女士',4270,'paid',6],
  ['ORD-260112','线下零售','store','pink','真皮卡包','秦先生',3210,'paid',6],
  ['ORD-260113','官网商城','globe','blue','智能手表','许女士',5290,'unpaid',5],
  ['ORD-260114','小程序商城','phone','cyan','折叠便携雨伞','刘先生',1590,'paid',5],
  ['ORD-260115','天猫旗舰店','bag','violet','家用香氛套装','冯女士',2350,'cancelled',4],
  ['ORD-260116','抖音商城','play','lime','无线充电底座','沈先生',3480,'paid',4],
  ['ORD-260117','企微订单','chat','amber','旅行洗护包','赵女士',1980,'paid',3],
  ['ORD-260118','线下零售','store','pink','棉麻家居鞋','黄先生',2780,'unpaid',2],
].map(([id,channel,icon,color,product,customer,amount,status,day],index)=>({
  id,channel,icon,color,product,customer,amount,status,quantity: 2+(index%4),
  createdAt: `2026-10-${String(day).padStart(2,'0')}T${index%2?'16':'20'}:50:00+08:00`,
  note: '公开合成演示订单，用于验证列表和编辑流程。',
}));

export const NOTIFICATION_FIXTURES = [
  {id:'n1',title:'本月销售目标已完成 58%',description:'经营总览的演示指标已更新。',time:'刚刚',read:false},
  {id:'n2',title:'有 5 笔演示订单等待付款',description:'可在订单列表筛选、查看和编辑。',time:'12 分钟前',read:false},
  {id:'n3',title:'月度预算使用率达到 78%',description:'打开月度预算卡片可调整演示预算。',time:'1 小时前',read:false},
];
