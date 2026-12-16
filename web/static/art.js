// Original doodles: people at a networking event, each with a name badge that lights up once they have met someone.
const Art=(()=>{
 const hair=[
  '<path class="ink" d="M-25-163C-29-188-8-197 8-192 25-195 31-178 25-162 15-176-8-174-25-163Z"/>',
  '<path class="ink" d="M-28-138C-38-180-21-194 0-194 23-194 38-179 28-138 22-146 23-161 18-171 4-167-9-168-18-173-20-160-21-147-28-138Z"/>',
  '<path class="ink" d="M-25-161C-27-184-13-189 0-189 15-189 28-183 25-160 14-173-11-174-25-161Z"/><circle class="ink" cx="1" cy="-200" r="9"/>',
  '<path class="ink" d="M-25-158C-38-166-32-182-22-181-22-194-7-199 1-191 10-200 24-193 22-182 34-181 36-166 25-158 22-168 12-173 4-170-6-175-20-170-25-158Z"/>',
  '','<path d="M-24-166C-21-184-8-186 3-185 16-185 23-176 24-167"/>'];
 const scarf='<path class="ink" d="M-31-120C-42-178-22-197 1-197 25-197 42-177 31-120 14-112-15-112-31-120Z"/>';
 const glasses='<circle cx="-9" cy="-157" r="7.5"/><circle cx="11" cy="-157" r="7.5"/><path d="M-1-158L3-158"/>';
 const arms={down:'M25-112C36-98 39-80 35-61',hip:'M25-112C48-101 47-82 29-74',wave:'M25-112C43-115 53-131 57-153',shake:'M25-112C35-95 46-88 63-87',hold:'M25-112C35-91 43-89 52-95'};
 const cup='<path class="body" d="M43-117L48-89 64-89 69-117Z"/><path d="M40-118C52-122 62-121 72-118M52-129C48-136 56-139 52-147M62-129C58-136 66-139 62-147"/>';
 const phone='<path class="body" d="M46-124L64-126 67-92 49-90Z"/>';
 function person(x,y,{h=0,met=0,flip=0,l='down',r='down',s=1,look=0,extra=''}={}){
  return `<g transform="translate(${x} ${y}) scale(${flip?-s:s} ${s})">
  <path d="M-14-52C-13-30-16-14-15-2L-28 0M14-52C15-32 13-14 15-2L28-1"/>
  <path class="body" d="M-24-121C-33-100-31-70-28-50L28-51C31-72 32-100 24-121 9-129-10-129-24-121Z"/>
  <path d="M-11-126L-2-94M11-126L3-94"/><path class="badge${met?' met':''}" d="M-12-94L12-95 13-72-11-71Z"/>
  ${h==4?scarf:''}<path class="head" d="M-24-156C-25-176-13-183 0-183 16-183 26-174 25-155 24-138 13-131 0-131-14-131-23-139-24-156Z"/>${hair[h]||''}
  <circle class="dot" cx="${-9+look}" cy="-157" r="3.1"/><circle class="dot" cx="${11+look}" cy="-157" r="3.1"/>
  <path d="${met?`M${-8+look}-146C${-3+look}-136 ${6+look}-136 ${10+look}-147`:`M${-5+look}-144C${0+look}-141 ${5+look}-141 ${9+look}-145`}"/>${h==5?glasses:''}
  <path d="${arms[r]}"/><path transform="scale(-1 1)" d="${arms[l]}"/>${extra}</g>`}
 const bubble=(x,y,f)=>`<g transform="translate(${x} ${y}) scale(${f?-1:1} 1)"><path class="body" d="M-34-20C-14-26 18-26 35-19 42-7 41 9 33 16 12 21-4 20-12 19L-25 32-26 17C-40 11-42-11-34-20Z"/><path d="M-21-6C-8-10 2-2 20-7M-19 6C-8 3 0 8 10 5"/></g>`;
 const mirror=x=>`<g transform="scale(-1 1)">${x}</g>`,ground='<path d="M20 251C90 247 210 254 302 249"/>';
 const wrap=b=>`<svg class="art" viewBox="0 18 320 240" aria-hidden="true">${b}</svg>`;
 const shake=person(100,250,{h:1,met:1,r:'shake',l:'hip',look:3})+person(224,250,{h:0,met:1,flip:1,r:'shake',l:'hold',look:3,extra:mirror(cup)})+'<path class="body" d="M154 158C158 152 166 152 170 158 172 166 168 171 161 171 154 170 151 165 154 158Z"/><path d="M162 138L162 124M147 143L139 132M177 143L185 132"/>'+ground;
 const A={person,splash:wrap(shake),found:wrap(shake),
  lobby:wrap(person(160,250,{h:3,r:'hold',l:'hip',extra:cup})+ground),
  matching:wrap(person(84,250,{h:5,r:'hold',l:'hip',look:3,extra:phone})+person(238,250,{h:2,flip:1,r:'hold',l:'down',look:3,extra:phone})+bubble(160,62)+bubble(164,112,1)+ground),
  hunt:wrap(person(76,250,{h:1,r:'hold',l:'down',look:4,extra:phone})+person(178,249,{h:3,s:.62,l:'hip'})+person(232,249,{h:0,s:.62,met:1,r:'down',l:'down'})+person(286,249,{h:4,s:.62,r:'hip'})+ground),
  ended:wrap(person(104,250,{h:4,met:1,l:'wave'})+person(212,250,{h:5,met:1,r:'wave'})+ground),
  level:n=>`<span class="fl" aria-hidden="true">${'<svg viewBox="0 0 20 22"><path d="M7 1L13 1 13 5 18 5 18 21 2 21 2 5 7 5Z"/></svg>'.repeat(n)}</span>`};
 A.next=A.lobby;A.rematching=A.matching;A.alone=A.lobby;return A})();
