/** 创作入口的展示配置；不是商品、素材或生成结果，不写入业务存储。 */
const image = (name) => `${import.meta.env?.BASE_URL || '/static/'}creative-showcase/${name}`;
export const SHOWCASE_IMAGES = {
  perfume: image('lilac-perfume.png'),
  fragrance: image('fragrance.jpg'),
  sneaker: image('sneaker.jpg'),
  headphones: image('headphones.jpg'),
};
export const CREATIVE_SCENES = [
  { id: 'studio', title: '质感商品大片', category: 'image', mode: 'image', image: SHOWCASE_IMAGES.perfume, description: '柔和光影，让材质成为主角', style: '品牌宣传', background: '淡紫色影棚，柔和侧光，石材台面与丝绸背景' },
  { id: 'motion', title: '让商品动起来', category: 'video', mode: 'video', image: SHOWCASE_IMAGES.sneaker, description: '从一张实拍图，开始一段短片', style: '品牌宣传', background: '干净的品牌色影棚', motion: '镜头缓慢推进' },
  { id: 'lifestyle', title: '日常里的好设计', category: 'image', mode: 'image', image: SHOWCASE_IMAGES.headphones, description: '自然场景，传递商品的使用感', style: '生活实拍感', background: '自然光与柔和背景，保持商品真实的外观和比例' },
  { id: 'campaign', title: '品牌故事短片', category: 'promo', mode: 'promo', image: SHOWCASE_IMAGES.fragrance, description: '从卖点出发，组织完整表达', style: '品牌宣传', background: '温暖自然的生活场景', motion: '固定镜头，轻微光影' },
];
export const CREATIVE_TOOLS = [
  { mode: 'image', icon: 'spark', name: '文字生成图片', description: '把商品卖点变成视觉' },
  { mode: 'video', icon: 'play', name: '图片生成视频', description: '用一张好图讲好故事' },
  { mode: 'promo', icon: 'store', name: '宣传短片', description: '策划你的品牌表达' },
  { mode: 'slideshow', icon: 'apps', name: '实拍图片拼接', description: '多图本机合成，开箱即用' },
];
