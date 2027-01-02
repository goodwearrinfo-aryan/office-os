"use strict";
window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.settings = (data, ui) => {
  const {can, you, frozen, calls, install, people, invites, devices, handoff} = data;

  const roleText = (role) => {
    if (role === "admin") return "Owner";
    if (role === "viewer") return "Can look";
    if (role === "operator") return "Can ask for work";
    if (role === "approver") return "Can approve";
    return role;
  };

  const opt = (value, text, selected) => ["option", {value, selected: selected || false}, text];

  // Section 1: Install
  const sec1 = ["section", {class: "set"},
    ["h2", {}, "Put Office on your phone and laptop"],
    ["p", {}, install],
    ["p", {}, "One app from the web, no store fee."]
  ];

  // Section 2: People
  const peopleList = ["ul", {class: "list"}];
  for (const p of people) {
    const isYou = p.person === you;
    const li = ["li", {}, p.person + ", "];
    if (can && !isYou) {
      li.push(["select", {act: "role", ref: p.person, label: "Role"},
        opt("viewer", "Can look", p.role === "viewer"),
        opt("operator", "Can ask for work", p.role === "operator"),
        opt("approver", "Can approve", p.role === "approver")
      ]);
    } else {
      li.push(roleText(p.role));
    }
    peopleList.push(li);
  }
  for (const inv of invites) {
    const li = ["li", {}, inv.person, " "];
    if (can) {
      li.push(["button", {act: "cancel-invite", ref: inv.id}, "Take back"]);
    }
    peopleList.push(li);
  }

  const sec2 = ["section", {class: "set"}, ["h2", {}, "People in this office"]];
  if (can) {
    sec2.push(["form", {act: "invite"},
      ["label", {for: "invite-email"}, "Email"],
      ["input", {id: "invite-email", type: "email", placeholder: "Email"}],
      ["label", {for: "invite-role"}, "Role"],
      ["select", {id: "invite-role", label: "Role"},
        opt("viewer", "Can look"),
        opt("operator", "Can ask for work"),
        opt("approver", "Can approve")
      ],
      ["button", {class: "btn", type: "submit"}, "Invite"]
    ]);
  }
  sec2.push(peopleList);
  sec2.push(["p", {}, "Each office keeps its own chats, jobs, files and people. Nobody sees another office."]);

  // Section 3: How much Office does by itself
  const sec3 = ["section", {class: "set"}, ["h2", {}, "How much Office does by itself"]];
  if (can) {
    for (const h of handoff) {
      sec3.push(["div", {class: "hand"}, ["span", {}, h.kind],
        ["div", {class: "seg", role: "group", label: h.kind},
          ["button", {act: "handoff", ref: h.kind, value: "keep", pressed: h.level === "keep"}, "I do it"],
          ["button", {act: "handoff", ref: h.kind, value: "draft", pressed: h.level === "draft"}, "Draft it for me"],
          ["button", {act: "handoff", ref: h.kind, value: "do", pressed: h.level === "do"}, "Just do it"]
        ]
      ]);
    }
  }
  sec3.push(["p", {}, "Messages to other people, money and deleting always wait for your yes, whatever you choose here."]);

  // Section 4: Cost
  const sec4 = ["section", {class: "set"},
    ["h2", {}, "Cost"],
    ["p", {}, "₹0 spent."],
    ["p", {}, `Office made ${calls} calls today, all to free models.`]
  ];

  // Section 5: Safety
  const sec5 = ["section", {class: "set"}, ["h2", {}, "Safety"]];
  if (can) {
    sec5.push(["button", {class: frozen ? "btn go" : "btn bad", act: frozen ? "unfreeze" : "freeze"}, frozen ? "Unfreeze Office" : "Freeze Office"]);
    sec5.push(["p", {}, "Every worker stops, and no work is lost."]);
  }

  // Section 6: Signed in on
  const devicesList = ["ul", {class: "list"}];
  for (const d of devices) {
    const li = ["li", {}, `${d.device}, ${d.when}`];
    if (!d.here) {
      li.push(["button", {act: "end-device", ref: d.id}, "Sign out"]);
    }
    devicesList.push(li);
  }
  const sec6 = ["section", {class: "set"},
    ["h2", {}, "Signed in on"],
    devicesList,
    ["button", {act: "sign-out"}, "Sign out of this device"]
  ];

  return ["div", {class: "col"}, ["h1", {}, "Settings"], sec1, sec2, sec3, sec4, sec5, sec6];
};
