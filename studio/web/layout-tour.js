'use strict';
const LayoutTour=(()=>{
  // A fixed example. The gate contract test reads this same JSON.
  const candidate=/* fixture:start */
  {
    "form": {
      "version": 1,
      "mode": "guided",
      "instructions": "Show both invitations, the volunteer roles and the schedule before the questions.",
      "fields": [
        {
          "id": "pick", "label": "Which invitation would you use?", "kind": "choice",
          "required": true, "help": "", "source": "",
          "options": [
            {"label": "First", "value": "first", "detail": "", "source": "/first"},
            {"label": "Second", "value": "second", "detail": "", "source": "/second"},
            {"label": "Neither", "value": "neither", "detail": "Both need more work.", "source": ""}
          ]
        },
        {
          "id": "feedback", "label": "What would you change?", "kind": "paragraph",
          "required": false, "help": "A word or two is enough.", "source": "", "options": []
        }
      ]
    },
    "inputs": {
      "first": "Have an hour to spare on April 20? Help the garden club set up, greet visitors or sort seeds at the park pavilion. Reply by April 15 with your preferred shift.",
      "second": "Help a neighbor grow their first tomato! Join our seed swap on April 20 at the park pavilion. No gardening experience needed. Reply by April 15 to claim a one-hour shift.",
      "roles": [
        {"Role": "Setup", "Shift": "9–10 am", "Task": "Set out trays and labels."},
        {"Role": "Greeter", "Shift": "10–11 am", "Task": "Welcome first-time visitors."},
        {"Role": "Seed sorter", "Shift": "11 am–noon", "Task": "Group packets by plant."}
      ],
      "timeline": [
        {"date": "2030-04-08", "title": "Send the invitation"},
        {"date": "2030-04-15", "title": "Collect shift requests"},
        {"date": "2030-04-17", "title": "Confirm shifts with volunteers"},
        {"date": "2030-04-20", "title": "Host the seed swap at the park pavilion"}
      ]
    },
    "design": {
      "headline": "Invite neighbors to help at the seed swap",
      "overview": "The garden club needs volunteers for three one-hour shifts. Which draft makes it easier for a newcomer to say yes?",
      "fields": [],
      "blocks": [
        {"kind": "pair", "title": "Two invitations", "text": "", "source": "/first", "other": "/second", "field": ""},
        {"kind": "table", "title": "Volunteer shifts on April 20", "text": "", "source": "/roles", "other": "", "field": ""},
        {"kind": "source", "title": "From invitation to seed swap", "text": "", "source": "/timeline", "other": "", "field": ""},
        {"kind": "field", "title": "", "text": "", "source": "", "other": "", "field": "pick"},
        {"kind": "field", "title": "", "text": "", "source": "", "other": "", "field": "feedback"}
      ]
    }
  }
  /* fixture:end */;
  const target='Invitation writer';

  function show(){
    if($('modal').open) return;
    const title='Try an Agent layout';
    modal(title,`
      <div class="tourIntro">
        <span class="tourTag">Offline example</span>
        <p>Explore a prepared layout. Studio won’t call a model, save your answers or send a request.</p>
      </div>
      <section id="tourForm">
        ${button('tourSkip','Jump to questions','quiet')}
        ${Forms.render(candidate,{},{title})}
        <p class="bad" role="alert" id="tourProblem"></p>
        <div class="tourFooter">
          ${button('tourRevise','Try requesting changes','quiet')}
          ${button('tourCheck','Preview answers','primary')}
        </div>
      </section>
      <section id="tourReview" tabindex="-1" hidden>
        <h3>Your sample answers</h3>
        <div id="tourSummary"></div>
        <div class="tourFooter">${button('tourBack','Edit answers')}${button('tourDone','Finish preview','primary')}</div>
      </section>
      <section id="tourRevision" tabindex="-1" hidden>
        <h3>Request changes from ${esc(target)}</h3>
        <p>This example lets you ask the writer for another draft. In a real run, sending this request can use more model calls.</p>
        <label>What should the writer change?
          <textarea id="tourNote" aria-describedby="tourNoteProblem" rows="4" maxlength="4000" autocomplete="off" placeholder="Mention the three shifts in the opening."></textarea>
        </label>
        <p class="bad" role="alert" id="tourNoteProblem"></p>
        <div id="tourExample" tabindex="-1" hidden>
          <h3>Sample request for ${esc(target)}</h3>
          <p id="tourNotePreview"></p>
          <p>A request for changes is separate from your answers. This preview sends neither.</p>
        </div>
        <div class="tourFooter">${button('tourReturn','Back to form')}${button('tourPreviewNote','Preview request','primary')}</div>
      </section>`);
    Forms.bindAnswers(candidate);
    function panel(id,focus=id){
      for(const name of ['tourForm','tourReview','tourRevision']) $(name).hidden=name!==id;
      $('modal').scrollTop=0;
      $(focus).focus();
    }
    const jump=()=>{
      const pick=Forms.raw(candidate).pick;
      const index=candidate.form.fields[0].options.findIndex(o=>o.value===pick);
      const first=$('answer0opt'+Math.max(0,index));
      first.focus();
      first.scrollIntoView({block:'center'});
    };
    click('tourSkip',jump);
    const choices=candidate.form.fields[0].options.map((_,i)=>$('answer0opt'+i));
    const choiceFor=pick=>candidate.form.fields[0].options.find(o=>o.value===pick);
    let invalid=[];
    function problem(controls=[],message=''){
      for(const control of invalid){
        control.removeAttribute('aria-invalid');
        control.removeAttribute('aria-describedby');
      }
      invalid=controls;
      $('tourProblem').textContent=message;
      for(const control of invalid){
        control.setAttribute('aria-invalid','true');
        control.setAttribute('aria-describedby','tourProblem');
      }
    }
    $('tourForm').oninput=event=>{
      if(!invalid.includes(event?.target)) return;
      const {pick,feedback}=Forms.raw(candidate);
      if(invalid===choices ? choiceFor(pick) : !feedback||feedback.trim()) problem();
    };
    click('tourCheck',()=>{
      const {pick,feedback}=Forms.raw(candidate);
      const choice=choiceFor(pick);
      if(!choice){
        problem(choices,'Choose First, Second or Neither to preview your answers.');
        jump();
        return;
      }
      if(feedback&&!feedback.trim()){
        problem([$('answer1')],'Enter a comment or clear the optional answer.');
        $('answer1').focus();
        return;
      }
      problem();
      $('tourSummary').innerHTML=`
        <p>Invitation · <strong>${esc(choice.label)}</strong></p>
        ${pick==='neither'?'<p>Choosing Neither records your answer. To ask for a rewrite, go back and select “Try requesting changes”.</p>':''}
        ${feedback?`<p class="tourText">${esc(feedback)}</p>`:'<p>No comment.</p>'}
        <details><summary>Exact answers</summary><pre>${esc(JSON.stringify({pick,feedback:feedback||null},null,2))}</pre></details>`;
      panel('tourReview');
    });
    click('tourBack',()=>{panel('tourForm','tourCheck');jump();});
    click('tourDone',closeModal);
    click('tourRevise',()=>panel('tourRevision','tourNote'));
    click('tourReturn',()=>panel('tourForm','tourRevise'));
    const note=$('tourNote');
    note.oninput=()=>{
      if(note.value.trim()){
        note.removeAttribute('aria-invalid');
        $('tourNoteProblem').textContent='';
      }
      $('tourExample').hidden=true;
      $('tourNotePreview').textContent='';
    };
    click('tourPreviewNote',()=>{
      if(!note.value.trim()){
        note.setAttribute('aria-invalid','true');
        $('tourNoteProblem').textContent='Describe the change you want to preview.';
        note.focus();
        return;
      }
      $('tourNotePreview').textContent=note.value;
      $('tourExample').hidden=false;
      $('tourExample').focus();
    });
  }
  return {show};
})();
