(function(){
var K='aasSM',L=localStorage,d=JSON.parse(L.getItem(K)||'{}'),u=decodeURIComponent(location.href);
var g=function(q,a){var e=document.querySelector(q);return e?e.getAttribute(a)||'':'';};
u+=' '+g('meta[property="og:url"]','content')+' '+g('link[rel=canonical]','href');
var m=u.match(/i\.(\d+)\.(\d+)/)||u.match(/\/(\d{3,})\/(\d{5,})/);
if(!m){alert(/login/.test(u)?'Shopee đang bắt đăng nhập. Hãy đăng nhập rồi mở lại sản phẩm.':'Chưa nhận ra trang sản phẩm. Hãy chụp màn hình gửi Claude. Địa chỉ: '+location.href.slice(0,200));return;}
var U=function(a){return a.filter(function(x,i){return x&&a.indexOf(x)==i;});},I=[],V=[],H=Math.max(1100,innerWidth*1.6),T=document.body.innerText,x,R;
document.querySelectorAll('img,source,[style*=file]').forEach(function(e){
var r=e.getBoundingClientRect(),t=r.top+scrollY,s=[e.src,e.srcset,e.getAttribute('style')].join(' '),x,R=/(susercontent\.com|cf\.shopee\.vn)\/file\/([^@?"'\s)\/,&]+)/g;
if(t<0||t>H||(e.tagName=='IMG'&&r.width&&r.width<30))return;
while(x=R.exec(s))I.push('https://down-vn.img.susercontent.com/file/'+x[2].replace(/\.(webp|jpe?g|png)$/i,'').replace(/_tn$/,''));
});
document.querySelectorAll('video,video source').forEach(function(e){V.push(e.currentSrc||e.src);});
performance.getEntriesByType('resource').forEach(function(e){V.push(e.name);});
var h=document.documentElement.innerHTML.replace(/\\u002F/g,'/').replace(/\\\//g,'/');R=/https?:\/\/[^"'\s<>]+?\.mp4[^"'\s<>]*/g;
while(x=R.exec(h))V.push(x[0].replace(/&amp;/g,'&'));
V=V.filter(function(v){return v&&!/^blob/.test(v)&&/\.mp4|vod\.susercontent|cvf\.shopee/i.test(v);});
var o=d[m[2]]||{i:[],v:[],t:Date.now()},p0=T.match(/₫\s?[\d.]+(\s?-\s?₫\s?[\d.]+)?|[\d.]{4,}\s?₫/),s0=T.match(/Đã bán\s*([\d.,]+\s?k?\+?)/i);
o.n=(g('meta[property="og:title"]','content')||document.title).replace(/\s*\|\s*Shopee.*$/i,'');
o.p=p0?p0[0]:o.p||'';o.b=s0?s0[1]:o.b||'';o.m=(g('meta[property="og:description"]','content')||g('meta[name=description]','content')).slice(0,700);
o.i=U(o.i.concat(I));o.v=U(o.v.concat(V));
if(!o.a)o.a=(prompt('Dán LINK AFFILIATE của sản phẩm này (link bạn vừa sao chép từ app Shopee):')||'').trim();
d[m[2]]=o;L.setItem(K,JSON.stringify(d));
var ks=Object.keys(d).sort(function(a,b){return d[a].t-d[b].t;}),n=ks.length;
var bf=function(id,k){var r=d[id];return '===== SẢN PHẨM '+k+'/'+n+' =====\nTên: '+r.n+'\nGiá: '+(r.p||'?')+'\nĐã bán: '+(r.b||'?')+'\nMô tả: '+r.m+'\nẢnh sản phẩm:\n'+r.i.join('\n')+'\nVideo sản phẩm:\n'+(r.v.join('\n')||'(không có)')+'\nLINK MUA (chỉ gắn vào video của sản phẩm này): '+(r.a||'CHƯA CÓ')+'\n';};
var cp=function(t){var a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove();alert('Đã sao chép. Mở Muse và dán vào.');};
var p=document.getElementById(K)||document.body.appendChild(document.createElement('div')),b='<button style="margin:4px;padding:10px;border:0;border-radius:8px;font-weight:bold" data-a=';
p.id=K;p.style.cssText='position:fixed;top:10px;right:10px;left:10px;max-width:360px;margin-left:auto;z-index:2147483647;background:black;color:white;padding:12px;border-radius:12px;font:15px sans-serif';
p.innerHTML='<b>Đã lưu: '+o.n.slice(0,50)+'</b><br>Giá: '+(o.p||'?')+' | Ảnh: '+o.i.length+' | Video: '+o.v.length+'<br>Link: '+(o.a?'✅ có':'❌ chưa có')+'<br>Danh sách: <b>'+n+'</b> sản phẩm<br>'+b+'c>Sao chép SP này cho Muse</button>'+b+'l>Sửa link</button>'+b+'f>Tải file tất cả SP</button>'+b+'x>Xóa hết</button>'+b+'q>Đóng</button>';
p.onclick=function(e){var a=e.target.getAttribute('data-a');
if(a=='q')p.remove();
if(a=='x'&&confirm('Xóa hết danh sách?')){L.removeItem(K);p.remove();}
if(a=='c')cp(bf(m[2],ks.indexOf(m[2])+1));
if(a=='l'){o.a=(prompt('Dán link affiliate:',o.a)||o.a).trim();d[m[2]]=o;L.setItem(K,JSON.stringify(d));alert('Đã lưu link.');}
if(a=='f'){var l=document.createElement('a');l.href=URL.createObjectURL(new Blob([ks.map(function(id,j){return bf(id,j+1);}).join('\n')],{type:'text/plain'}));l.download='san-pham-cho-muse.txt';document.body.appendChild(l);l.click();}
};
})();
