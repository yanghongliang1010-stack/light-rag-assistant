/** 普通用户看中文色名；任意选色按最近色系解释。 */
export const namedColors=[
 {name:'暖金',value:'#e7c98a'},{name:'铜色',value:'#d49b7a'},{name:'琥珀橙',value:'#ffad66'},
 {name:'珊瑚红',value:'#ff8d82'},{name:'玫瑰粉',value:'#f19ec2'},{name:'柔紫',value:'#c5acff'},
 {name:'晴蓝',value:'#8cbfff'},{name:'冰青',value:'#7bdde5'},{name:'薄荷绿',value:'#9ad6b1'},
 {name:'珍珠白',value:'#eee6da'},{name:'墨黑',value:'#17100f'},{name:'深海蓝',value:'#163b65'},
 {name:'森林绿',value:'#28573b'},{name:'朱红',value:'#bf3737'},
];
export function colorName(value){if(!/^#[\da-f]{6}$/i.test(value||''))return '跟随默认颜色';const rgb=hex=>hex.slice(1).match(/../g).map(n=>parseInt(n,16));const actual=rgb(value);const nearest=[...namedColors].sort((a,b)=>{const score=color=>rgb(color).reduce((sum,n,i)=>sum+(n-actual[i])**2,0);return score(a.value)-score(b.value);})[0];return nearest.value.toLowerCase()===value.toLowerCase()?nearest.name:`自定义${nearest.name}色系`;}
