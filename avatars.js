// Pixel avatars for the ten seats, named after Greek gods. Display only: players know each other as P0, P1, ...
const GODS=['Zeus','Hera','Athena','Apollo','Artemis','Hermes','Ares','Demeter','Poseidon','Hestia'];
const OLD_NAMES=['Ada','Bram','Cleo','Dev','Esme','Finn','Gia','Hugo','Ines','Jun'];
const god=n=>{const i=OLD_NAMES.indexOf(n); return i<0?n:GODS[i];};
const FACE=['..hssssssh..','..ssssssss..','..ssessess..','..ssssssss..','..sssmmsss..','...ssssss...','.rrrrrrrrrr.','rrrrrrrrrrrr'];
const BEARD=['..hssssssh..','..ssssssss..','..ssessess..','..hssssssh..','..hhhmmhhh..','...hhhhhh...','.rrrrrrrrrr.','rrrrrrrrrrrr'];
const AV={
 Zeus:{top:['......a.....','.....aa.....','...hhaahhh..','..hhhhhhhh..'],beard:1,h:'#e8e6df',s:'#e0a878',r:'#5b6ee1',a:'#f2c230'},
 Hera:{top:['............','..a.a..a.a..','..aaaaaaaa..','..hhhhhhhh..'],h:'#3a2a22',s:'#edc19a',r:'#8e4aa8',a:'#f2c230'},
 Athena:{top:['.....bb.....','....bbbb....','..aaaaaaaa..','..aaaaaaaa..'],h:'#9aa3ad',s:'#e6b88e',r:'#3f7d8c',a:'#9aa3ad',b:'#3d6fd6'},
 Apollo:{top:['.a...a...a..','...a.a.a....','...hhhhhh...','..hhhhhhhh..'],h:'#e0b040',s:'#f0c8a0',r:'#e07a2a',a:'#f6d860'},
 Artemis:{top:['....aa......','...a........','...haahhhh..','..hhhhhhhh..'],h:'#6b4a2e',s:'#e6b88e',r:'#3f8a56',a:'#dfe6ee'},
 Hermes:{top:['............','ww.aaaaaa.ww','.wwaaaaaaww.','..aaaaaaaa..'],h:'#b5562c',s:'#edc19a',r:'#c8a23a',a:'#c8a23a'},
 Ares:{top:['....bbbb....','...bbbbbb...','..aaaaaaaa..','..aaaaaaaa..'],h:'#4a4a52',s:'#d09a6e',r:'#a8332b',a:'#4a4a52',b:'#d8362c'},
 Demeter:{top:['...a..a..a..','...a..a..a..','..hahhahhah.','..hhhhhhhh..'],h:'#8a5a2c',s:'#edc19a',r:'#6f8f2f',a:'#e8c24a'},
 Poseidon:{top:['....a.a.a...','....a.a.a...','....aaaaa...','..hhhahhhh..'],beard:1,h:'#2f6f9e',s:'#d9a47a',r:'#1f8a8a',a:'#7fd6d0'},
 Hestia:{top:['.....b......','....bab.....','...bbabb....','..hhhhhhhh..'],h:'#7a3b2a',s:'#f0c8a0',r:'#b5502c',a:'#f6d860',b:'#f08a2a'}
};
function avatar(name,size){
 const g=AV[god(name)]; if(!g) return '';
 const rows=g.top.concat(g.beard?BEARD:FACE), col={h:g.h,s:g.s,r:g.r,a:g.a,b:g.b,w:'#f4f4f0',e:'#1c1a18',m:'#8a3a34'};
 let r='';
 rows.forEach((row,y)=>{for(let x=0;x<12;x++){const c=col[row[x]]; if(c) r+=`<rect x="${x}" y="${y}" width="1.02" height="1.02" fill="${c}"/>`;}});
 return `<svg class="av" width="${size}" height="${size}" viewBox="0 0 12 12" shape-rendering="crispEdges" role="img" aria-label="${god(name)}"><rect width="12" height="12" fill="#2b2a31"/>${r}</svg>`;
}
