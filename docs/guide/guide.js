"use strict";
const navLinks=[...document.querySelectorAll("#toc a")];
const articles=[...document.querySelectorAll("article.sheet")];
const menu=document.querySelector("#menu");
const zoomDialog=document.querySelector("#zoom");
const zoomImg=zoomDialog.querySelector("img");
const toc=document.querySelector("#toc");
const mobile=matchMedia("(max-width:880px)");

function sectionChanged(){
    // 在翻到页面末尾时保留最后一节高亮，短页面也能定位。
    const end=window.scrollY+innerHeight>=document.documentElement.scrollHeight-2;
    const index=end?articles.length-1:Math.max(0,articles.reduce((which,section,i)=>
        section.getBoundingClientRect().top<=innerHeight*0.32?i:which,0));
    navLinks.forEach((link,i)=>{
        if(i===index){
            if(link.hasAttribute("aria-current"))return;
            link.setAttribute("aria-current","location");
            if(!mobile.matches){
                const bounds=link.getBoundingClientRect();
                if(bounds.top<0||bounds.bottom>innerHeight)
                    toc.parentElement.scrollTop+=bounds.top-innerHeight/2;
            }
        }else link.removeAttribute("aria-current");
    });
}
function closeMenu(){menu.setAttribute("aria-expanded","false")}
menu.addEventListener("click",()=>menu.setAttribute("aria-expanded",String(menu.getAttribute("aria-expanded")!=="true")));
navLinks.forEach(link=>link.addEventListener("click",()=>{
    closeMenu();
    if(location.hash===link.hash)document.querySelector(link.hash).scrollIntoView();
}));
document.addEventListener("keydown",e=>{if(e.key==="Escape")closeMenu()});
document.querySelectorAll(".shot").forEach(button=>{
    button.addEventListener("click",()=>{
        const image=button.querySelector("img");
        zoomImg.src=image.src;
        zoomImg.alt=image.alt;
        zoomDialog.showModal();
    });
});
zoomDialog.addEventListener("click",()=>zoomDialog.close());
zoomDialog.addEventListener("close",()=>zoomImg.removeAttribute("src"));
document.querySelector("#print").addEventListener("click",()=>window.print());
let scheduled=false;
function update(){
    if(scheduled)return;
    scheduled=true;
    requestAnimationFrame(()=>{scheduled=false;sectionChanged()});
}
window.addEventListener("scroll",update,{passive:true});
window.addEventListener("resize",update);
window.addEventListener("load",update);
update();
