(function(){
var K='aasSM',L=localStorage,d=JSON.parse(L.getItem(K)||'{}'),u=decodeURIComponent(location.href);
var g=function(q,a){var e=document.querySelector(q);return e?e.getAttribute(a)||'':'';};
u+=' '+g('meta[property="og:url"]','content')+' '+g('link[rel=canonical]','href');
var m=u.match(/i\.(\d+)\.(\d+)/)||u.match(/\/(\d{3,})\/(\d{5,})/);
if(!m){alert(/login/.test(u)?'Shopee đang bắt đăng nhập. Hãy đăng nhập rồi mở lại sản phẩm.':'Chưa nhận ra trang sản phẩm. Hãy chụp màn hình gửi Claude. Địa chỉ: '+location.href.slice(0,200));return;}
var U=function(a){return a.filter(function(x,i){return x&&a.indexOf(x)==i;});},I=[],V=[],H=Math.max(1100,innerWidth*1.6);
document.querySelectorAll('img,source,[style*=file]').forEach(function(e){
var r=e.getBoundingClientRect(),t=r.top+scrollY,s=[e.src,e.srcset,e.getAttribute('style')].join(' '),x,R=/(susercontent\.com|cf\.shopee\.vn)\/file\/([^@?"'\s)\/,&]+)/g;
if(t<0||t>H||(e.tagName=='IMG'&&r.width&&r.width<30))return;
while(x=R.exec(s))I.push('https://down-vn.img.susercontent.com/file/'+x[2].replace(/\.(webp|jpe?g|png)$/i,'').replace(/_tn$/,''));
});
document.querySelectorAll('video,video source').forEach(function(e){V.push(e.currentSrc||e.src);});
performance.getEntriesByType('resource').forEach(function(e){V.push(e.name);});
var h=document.documentElement.innerHTML.replace(/\\u002F/g,'/').replace(/\\\//g,'/'),x,R=/https?:\/\/[^"'\s<>]+?\.mp4[^"'\s<>]*/g;
while(x=R.exec(h))V.push(x[0].replace(/&amp;/g,'&'));
V=V.filter(function(v){return v&&!/^blob/.test(v)&&/\.mp4|vod\.susercontent|cvf\.shopee/i.test(v);});
var o=d[m[2]]||{i:[],v:[]};
o={s:m[1],n:((document.querySelector('meta[property="og:title"]')||{}).content||document.title).replace(/\s*\|\s*Shopee.*$/i,''),i:U(o.i.concat(I)),v:U(o.v.concat(V))};
d[m[2]]=o;L.setItem(K,JSON.stringify(d));
var p=document.getElementById(K)||document.body.appendChild(document.createElement('div')),n=Object.keys(d).length,b='<button style="margin:4px;padding:9px;border:0;border-radius:8px;font-weight:bold" data-a=';
p.id=K;p.style.cssText='position:fixed;top:10px;right:10px;left:10px;max-width:340px;margin-left:auto;z-index:2147483647;background:black;color:white;padding:12px;border-radius:12px;font:15px sans-serif';
p.innerHTML='<b>Đã lưu: '+o.n.slice(0,50)+'</b><br>Ảnh: '+o.i.length+' | Video: '+o.v.length+(o.v.length?'':'<br><small>Có video? Cho video chạy 2 giây rồi bấm lại nút.</small>')+'<br>Tổng: <b>'+n+'</b> sản phẩm<br>'+b+'c>Xuất file CSV</button>'+b+'x>Xóa hết</button>'+b+'q>Đóng</button>';
p.onclick=function(e){var a=e.target.getAttribute('data-a');
if(a=='q')p.remove();
if(a=='x'&&confirm('Xóa hết danh sách?')){L.removeItem(K);p.remove();}
if(a=='c'){var mx=0,k=Object.keys(d),q=function(s){return '"'+String(s).replace(/"/g,'""')+'"';},rows=[];
k.forEach(function(id){mx=Math.max(mx,d[id].i.length);});
var hd=['itemId','shopId','Tên sản phẩm','Link sản phẩm','Video','Số ảnh'];for(var j=1;j<=mx;j++)hd.push('Ảnh '+j);rows.push(hd.map(q).join(','));
k.forEach(function(id){var r=d[id],c=[id,r.s,r.n,'https://shopee.vn/product/'+r.s+'/'+id,r.v.join(' '),r.i.length];for(var j=0;j<mx;j++)c.push(r.i[j]||'');rows.push(c.map(q).join(','));});
var l=document.createElement('a');l.href=URL.createObjectURL(new Blob(['﻿'+rows.join('\r\n')],{type:'text/csv'}));l.download='shopee-anh-video.csv';document.body.appendChild(l);l.click();}
};
})();
