'use strict'
// Cogniva office art from the approved local prototype, with live seating supplied by the caller.
window.PixelOffice=(()=>{
 let timer=0
 function stop(){clearInterval(timer);timer=0}
function layout(total,compact){
 const pair=total===1,cols=compact?2:total<=4?2:total<=9?3:4;
 const W=cols===2?480:cols*176+42,rows=pair?0:Math.ceil(total/cols),H=pair||!total?297:218+rows*116;
 const seats=[[pair?137:W/2,154]];
 for(let n=0;n<total;n++){
 const k=Math.floor(n/cols),inRow=Math.min(total-k*cols,cols);
 seats.push(pair?[344,154]:[Math.round(W/2+((n%cols)-(inRow-1)/2)*(W-44)/cols),267+k*116])
 }
 return {W,H,cols,pair,rows,seats}
}
function paintRoom(board,work,layout,paused){
 const {W,H,cols,pair,rows,seats}=layout;
 const back=document.createElement('canvas');back.width=board.width=W;back.height=board.height=H;
 let g=back.getContext('2d'),seed=391;
 const r=(x,y,w,h,c)=>{g.fillStyle=c;g.fillRect(Math.round(x),Math.round(y),w,h)},box=(x,y,w,h,c,d=2)=>{r(x+d,y,w-2*d,h,c);r(x,y+d,w,h-2*d,c)};
 const dots=(x,y,a,p)=>a.forEach((s,i)=>[...s].forEach((k,j)=>{if(p[k])r(x+j*2,y+i*2,2,2,p[k])}));
 const pick=n=>{seed=(seed*16807)%2147483647;return seed%n};
 const ink='#413d5d',wood='#ae6853',gold='#ffc960',cream='#fffbea',mint='#4eae93',shadow='#904f5535',night='#385477';
 const pot=(x,y,z=1)=>{
 g.save();g.translate(x,y);g.scale(z,z);
 box(-10,-2,22,5,shadow);box(-8,-12,16,13,'#976055');r(-7,-11,14,11,'#e68658');r(-6,-8,7,8,'#ffb56d');r(-9,-13,18,5,wood);r(-9,-13,18,3,'#fed591');
 dots(-13,-32,['..bb..gg.....','.babb.gag..gg','..abb.gag.gag','...bbbgaggag.','.....bgagga..','gggg..bgga.bb','gaggg.bg.bbab','..ggggbbbab..','....gbbbb....','......b......'],{a:'#a4d268',b:'#36867d',g:'#62b56f'});g.restore()
 };
 g.save();g.scale(W/480,1);r(0,0,480,H,'#f7e6cb');
 for(let x=0;x<480;x+=15)r(x,0,1,102,'#ead7be');
 r(0,75,480,23,'#a0c6cc');for(let x=0;x<480;x+=10)r(x,75,2,21,'#8eb2be');
 r(0,74,480,3,'#668fa3');r(0,75,480,1,'#d4ede5');r(0,96,480,6,'#6a6375');
 r(0,96,480,2,'#9b8990');r(0,102,480,H-102,'#d49675');
 for(let y=102;y<H;y+=12)for(let x=-pick(81);x<480;x+=81){
 r(x,y,80,11,['#f2c194','#f5c798','#f4c498','#edb98f'][pick(4)]);r(x,y,80,1,'#fcd4aa');
 for(let j=0;j<3;j++)r(x+pick(54),y+3+pick(7),6+pick(19),1,'#df9c6e52')
 }
 r(0,102,480,6,shadow);
 // Daylight and skyline
 box(90,9,300,68,shadow);r(92,6,296,66,night);r(94,8,292,62,cream);r(97,11,286,56,'#9ddcfa');
 r(97,26,286,41,'#afe4fc');r(97,38,286,29,'#ceeeff');
 for(const [x,y] of [[109,21],[144,28],[222,15],[290,20],[349,29]]){
 box(x,y,20,7,'#fffefa');box(x-7,y+3,35,4,'#fffefa');r(x+32,y+5,7,2,'#fffefa')}
 for(let j=0;j<2;j++)for(let x=97;x<369;){
 const w=10+pick(13),h=8+pick(26-j*10),c=j?'#79aad0':'#96c3e4';
 r(x,68-h,w,h,c);r(x+2,66-h,4,2,c);r(x+w-4,68-h,4,h,j?'#92c6e5':'#b2d5ed');
 for(let yy=72-h;yy<65;yy+=5)for(let xx=x+2;xx<x+w-5;xx+=5)r(xx,yy,2,2,pick(3)?'#c3edfb':'#ffe6ab');
 x+=w+2}
 for(let x=97;x<374;x+=8){let h=2+pick(6);box(x,67-h,11,h+2,'#7cb8a6');r(x+1,66-h,6,2,'#b7db9b')}
 r(94,68,292,3,cream);for(let x=115;x<369;x+=72)for(let j=0;j<26;j++){r(x+j,61-2*j,7,2,'#ffffff48');r(x+j+10,61-2*j,2,2,'#ffffff52')}
 for(let x=151;x<=330;x+=59){r(x,9,6,60,night);r(x+1,8,4,62,cream)}
 r(88,71,304,6,wood);r(88,70,304,4,'#fff4d4');r(89,77,302,3,shadow);
 for(let i=0;i<116;i++)for(let x of [122,186,299])r(x-i,102+i,52,1,'#fffdcf44');
 // Wall furnishings
 function lamp(x,h){r(x,0,2,h,ink);box(x-4,h,10,5,ink);box(x-8,h+4,18,7,'#326884');r(x-11,h+9,24,4,night);r(x-9,h+12,20,2,gold);box(x-3,h+12,8,5,cream,1)}
 lamp(153,18);lamp(330,18);
 box(10,12,60,96,shadow);r(9,10,59,94,wood);r(11,11,55,90,'#edac70');
 for(let y of [34,56,78,100]){
 r(14,y-19,49,19,'#85545c');r(12,y,53,2,'#ffd38f');
 if(y===78){r(16,y-13,22,13,'#ebb57e');r(22,y-10,9,3,cream);r(40,y-15,20,15,'#88b4ba');r(46,y-11,9,3,cream);continue}
 for(let x=15;x<59;x+=6){let h=10+pick(9);r(x,y-h,5,h,['#da7975','#76bdb2','#f0c66e','#798ccd','#f8dba7'][pick(5)]);r(x,y-h+3,5,2,cream)}
 }
 box(410,9,24,24,night,5);box(412,11,20,20,cream,5);r(421,14,2,8,night);r(422,21,6,2,night);
 r(441,14,30,36,wood);r(443,16,26,32,cream);r(446,19,20,26,'#9bdded');box(457,22,6,6,gold,1);for(let j=0;j<9;j++){r(446,44-j,18-j*2,1,mint);r(464-j,44-j,2+j,1,'#44778c')}
 box(401,79,73,32,shadow);r(402,74,69,31,wood);r(404,77,65,26,'#efac75');
 for(let x of [407,438]){r(x,80,28,22,'#ffcf93');r(x+10,84,8,2,wood)}
 r(398,72,77,5,wood);r(398,72,77,3,'#ffda9e');box(410,47,26,25,ink);r(412,49,22,6,'#8392aa');r(414,57,17,12,'#302e49');r(419,61,8,7,cream);r(430,51,2,2,gold);pot(455,72,.6);pot(364,70,.72);pot(112,70,.68);
 g.restore();
 // The reading nook stays beside the owner's desk, outside the work aisles.
 function rug(x,y,w,h,a,b,c){
 box(x,y+3,w,h,'#9c615145',9);box(x,y,w,h,a,9);box(x+2,y+2,w-4,h-4,b,8);
 box(x+6,y+6,w-12,h-12,cream,7);box(x+8,y+8,w-16,h-16,b,6);
 for(let j=y+15;j<y+h-12;j+=9)for(let k=x+14;k<x+w-10;k+=9)r(k,j,2,2,c)
 }
 function couch(x,y){
 box(x-51,y+5,108,18,shadow,6);r(x-43,y+13,7,8,ink);r(x+37,y+13,7,8,ink);
 box(x-46,y-31,92,45,ink,6);box(x-44,y-29,88,39,'#508799',5);
 for(let j of [-36,1]){box(x+j,y-26,35,20,'#8ed1cf',3);r(x+j+3,y-25,28,3,'#b1e5db');box(x+j,y-4,35,11,'#82bdbb',2);r(x+j+2,y-3,31,2,'#b0e3d1')}
 for(let j of [-52,37]){box(x+j,y-14,15,31,ink,3);box(x+j+2,y-12,11,27,'#4f8e9b',3);r(x+j+3,y-11,9,7,'#9bd5cd')}
 box(x-32,y-18,19,16,wood,2);box(x-31,y-17,17,14,gold,2);r(x-25,y-16,4,12,'#fff2ab');
 }
 function stand(x,y){
 r(x-29,y-3,6,18,ink);r(x+23,y-3,6,18,ink);box(x-33,y-7,66,13,ink);r(x-31,y-5,62,9,wood);
 box(x-35,y-12,70,12,'#a9523a');box(x-34,y-11,68,9,'#ffd28f');pot(x-18,y-8,.76);
 r(x+4,y-12,21,5,night);r(x+5,y-11,18,3,cream);r(x+8,y-16,21,5,mint);r(x+9,y-15,18,2,cream)
 }
 if(pair){
 rug(37,137,W-74,73,'#368e8c','#86c7bd','#baddd3');couch(144,250);stand(250,258);pot(38,276,1.6);pot(W-45,269,1.35);pot(W/2,150,1.16)
 }else{
 rug(W/2-99,134,198,72,'#bd7851','#e9a46b','#f8c88d');
 const side=(W-198)/4;
 couch(Math.round(side)+12,151);stand(W-Math.round(side)-4,148);pot(27,192,1.4);pot(W-24,191,1.52);
 if(cols>2){pot(Math.round(side+84),145,1.2);pot(W-Math.round(side)-65,149,1.12)}
 if(rows)rug(22,246,W-44,H-259,'#4a869c','#83beba','#a7d6cb');
 for(let j=1;j<rows;j++){r(45,246+116*j-10,W-90,1,'#b4dcd0');r(45,246+116*j-8,W-90,1,'#6ea8a5')}
 }
 function worker(x,y,slot,f){
 const w=work[slot],owner=slot===0,i=owner?4:w.id%4,on=owner||!w.away,busy=!owner&&w.busy,t=f+7*slot,bounce=busy&&t%6<3?1:0;
 const variant=owner?4:w.id<4?w.id:5+((w.id-4)%8);
 const [hair,shade,top,light]=[['#554253','#92605b','#4981ca','#94ceff'],['#49365a','#765787','#795cbe','#c7a3ed'],['#ad543a','#ef9554','#178578','#58c7aa'],['#293550','#53577c','#3d63a9','#739cfa'],['#393248','#725062','#296160','#70bca3'],['#713738','#d97e5c','#b3404d','#ff98a4'],['#424a50','#77857a','#247a72','#98ddc5'],['#694b36','#be8c52','#c2762c','#ffd669'],['#243865','#3e78a2','#2777aa','#7fdced'],['#914451','#ba626f','#964c81','#ffb7cf'],['#754229','#db844a','#b25137','#ffc096'],['#4e365e','#8955a0','#65499b','#d8b2ff'],['#506585','#8fa7ba','#286378','#77b6bd']][variant];
 const X=x-20,Y=y-29+bounce,skin='#ffcc9c',edge='#e29378';
 box(x-68,y+14,142,22,'#34446138',6);
 box(X-24,y-34,48,52,ink,5);box(X-22,y-32,44,48,owner?'#ac5a43':'#637591',4);r(X-19,y-30,36,4,owner?gold:'#919cb5');
 if(on){
 if(i===1||i===0)box(X-22,Y-9,44,35,ink,5);
 box(X-17,Y+12,34,26,ink,5);box(X-15,Y+14,30,22,top,4);r(X-11,Y+14,22,3,light);
 r(X-5,Y+14,10,4,cream);r(X-2,Y+17,4,4,cream);
 box(X-21,Y-19,42,34,ink,7);box(X-16,Y-23,32,37,ink,5);
 if(i===0){box(X-22,Y-26,15,13,ink,4);box(X-20,Y-24,11,9,hair,3);r(X-18,Y-17,10,3,gold)}
 box(X-19,Y-17,38,30,hair,5);box(X-14,Y-21,28,20,hair,4);
 if(i===3){r(X-12,Y-24,7,4,ink);r(X-8,Y-26,4,4,ink);r(X+2,Y-25,7,5,ink)}
 box(X-16,Y-7,34,23,ink,6);box(X-14,Y-7,30,21,edge,5);box(X-14,Y-8,30,20,skin,5);
 r(X-16,Y-11,33,6,hair);r(X-16,Y-7,6,7,hair);r(X+12,Y-6,5,5,hair);
 for(let j=0;j<3;j++){r(X-11+7*j,Y-6,4,3+(i+j)%3,hair);r(X-13+7*j,Y-16+(j===0?2:0),5,3,shade)}
 const blink=t%27===0;
 for(let k of [-6,7]){r(X+k,Y+(blink?5:0),3,blink?1:6,ink);if(!blink)r(X+k,Y,1,2,cream);r(X+k-1,Y+7,5,2,'#f79680')}
 r(X,Y+8,3,1,wood);
 if(owner){r(X-3,Y+15,6,9,gold);r(X-15,Y-20,20,5,hair);r(X-17,Y-14,15,5,hair);r(X+7,Y-17,9,6,hair);r(X+10,Y-14,6,2,shade);r(X-15,Y-10,5,10,hair);r(X-2,Y+8,5,1,wood)}
 if(i===1){for(let k of [-10,3]){box(X+k,Y-2,11,10,ink);box(X+k+1,Y-1,9,8,'#b6ebff42',1);r(X+k+2,Y-1,3,1,cream)}r(X,Y+1,4,2,ink)}
 if(w.id>=4&&w.id%3===0){r(X-17,Y-18,34,6,light);r(X-22,Y-13,25,3,top)}
 if(i===3){for(let k of [-22,17]){box(X+k,Y-7,7,15,ink);r(X+k+2,Y-5,4,10,light)}r(X-11,Y-22,24,2,light)}
 if(w.id>=4){r(X-11,Y-20,22,3,light);r(X+9,Y-17,8,3,light);if(w.id%2===0)box(X-17,Y-24,12,7,shade)}
 if(i===2){r(X+11,Y-10,9,3,gold);r(X+14,Y-13,3,9,gold)}
 }
 // twin pedestal desk
 r(x-60,y+10,13,22,ink);r(x-57,y+10,8,20,wood);r(x+30,y+8,32,24,ink);r(x+32,y+8,28,22,wood);
 for(let dy of [14,22]){r(x+32,y+dy,27,7,'#e89b63');r(x+41,y+dy+1,8,2,ink)}
 r(x-50,y+8,80,12,wood);r(x-50,y+15,80,5,'#96554c');
 box(x-67,y-5,134,20,ink);r(x-65,y-3,130,16,'#d08158');r(x-65,y-3,130,12,'#f2b875');r(x-65,y+8,130,2,'#ffe1a4');
 r(x-40,y,41,9,ink);r(x-39,y+1,39,6,'#9bacc7');for(let a=-38;a<0;a+=4)r(x+a,y+2,3,2,cream);
 if(on){for(let k of [-13,12]){const h=busy&&((t+(k<0?0:2))%4<2)?2:0;box(X+k-6,y-11-h,13,14,ink);box(X+k-4,y-10-h,9,9,top);r(X+k-4,y-5-h,9,3,light);box(X+k-4,y-3-h,9,7,skin,1)}
 if(!busy&&!owner){const by=y-8-(t%14<5?1:0);box(X-13,by,27,13,ink);r(X-12,by+1,24,9,cream);r(X-12,by+3,24,8,i===2?mint:top);r(X-1,by+2,2,10,ink);r(X+3,by+5,6,2,cream)}
 }
 box(x+11,y+2,28,5,ink,1);r(x+21,y-5,8,10,'#7f8098');box(x+3,y-31,44,30,ink);r(x+6,y-28,38,23,on?'#203858':'#596781');r(x+23,y-4,5,1,on?'#70ebbd':'#b8bec9');
 if(busy){r(x+6,y-28,38,3,top);for(let j=0;j<5;j++){let len=(j*7+i*5)%16+9;r(x+9+j%2*4,y-23+j*4,j===4?(t%10)*2+2:len,2,[light,'#fbcb86','#8ae2ca'][j%3])}}
 else if(on){box(x+20,y-24,9,9,gold);for(let j=0;j<12;j++){r(x+6,y-6-j,24-j*2,1,'#5373ad');r(x+43-j*2,y-6-j,1+j*2,1,'#86bdcf')}}
 if(owner){
 r(x-64,y+10,128,16,ink);r(x-62,y+11,124,13,'#945149');r(x-56,y+12,111,2,'#c67750');
 r(x-55,y+21,110,1,gold);box(x-14,y+13,28,10,ink);r(x-12,y+14,24,7,gold);
 r(x-22,y-3,16,10,cream);r(x-19,y-1,10,1,wood);r(x-19,y+2,8,1,wood);r(x-12,y-5+(f%3),2,8,night);
 r(x+48,y,14,3,ink);r(x+55,y-26,3,27,ink);r(x+46,y-28,11,3,ink);box(x+43,y-30,11,8,wood);r(x+41,y-27,15,5,gold);r(x+42,y-22,13,2,cream)
 }else if(i%2){pot(x+54,y+4,.62)}else{for(let j=0;j<3;j++){r(x+45,y+1-j*5,18-j,5,[top,wood,mint][j]);r(x+48,y+2-j*5,15-j,2,cream)}}
 if(on){box(x-59,y-6,7,8,ink,1);box(x-55,y-9,11,13,ink,1);r(x-54,y-7,9,10,cream);r(x-53,y-7,7,2,wood);r(x-54,y-3,9,2,light);
 for(let j=0;j<3;j++)r(x-51+((t+j)%4<2?0:2),y-12-j*3,2,3,'#fffbedbd')}
 }
 function paint(f){
 g.drawImage(back,0,0);seats.forEach(([x,y],i)=>worker(x,y,i,f));
 const n=f%20<9?0:1;
 g.save();g.translate(pair?327:W-107,pair?244-n:177-n);
 dots(0,0,['..............a....a','....aaaaaaa...aa..aa','..aafooooooaaaofaafoa','.afoffoooffooaffffffa','aooofffffffffffofffoa','aooooooofffffffafafaa','afooffffffffffffffffa','.aaooooobbbbbbbaaaab.','...aaaaaaa..aaaa.....'],{a:'#774754',o:'#e8924f',f:'#ffedcc',b:'#c37e64'});g.restore()
 }
 g=board.getContext('2d');let f=0;paint(0);
 if(!paused)timer=setInterval(()=>{if(!board.isConnected)return stop();if(!document.hidden)paint(++f)},165)
}
 return {layout,paintRoom,stop}
})()
