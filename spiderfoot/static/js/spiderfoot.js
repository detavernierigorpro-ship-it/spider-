//-------------------------------------------------------------------------------
// Name:         spiderfoot.js
// Purpose:      All the javascript code for the spiderfoot aspects of the UI.
//
// Author:      Steve Micallef <steve@binarypool.com>
//
// Created:     03/10/2012
// Copyright:   (c) Steve Micallef 2012
// Licence:     MIT
//-------------------------------------------------------------------------------

// Toggler for theme
document.addEventListener("DOMContentLoaded", () => {
  const themeToggler = document.getElementById("theme-toggler");
  const head = document.getElementsByTagName("HEAD")[0];
  const togglerText = document.getElementById("toggler-text");
  let link = document.createElement("link");

  if (localStorage.getItem("mode") === "Light Mode") {
    togglerText.innerText = sf.t("Dark Mode");
    document.getElementById("theme-toggler").checked = true; // ensure theme toggle is set to dark
  } else { // initial mode ist null
    togglerText.innerText = sf.t("Light Mode");
    document.getElementById("theme-toggler").checked = false; // ensure theme toggle is set to light
  }


  themeToggler.addEventListener("click", () => {
    togglerText.innerText = sf.t("Light Mode");

    if (localStorage.getItem("theme") === "dark-theme") {
      localStorage.removeItem("theme");
      localStorage.setItem("mode", "Dark Mode");
      link.rel = "stylesheet";
      link.type = "text/css";
      link.href = "${docroot}/static/css/spiderfoot.css";

      head.appendChild(link);
      location.reload();
    } else {
      localStorage.setItem("theme", "dark-theme");
      localStorage.setItem("mode", "Light Mode");
      link.rel = "stylesheet";
      link.type = "text/css";
      link.href = "${docroot}/static/css/dark.css";

      head.appendChild(link);
      location.reload();
    }
  });
});

var sf = {};

// Languages: the texts of the interface, translated, are put in the page by
// HEADER.tmpl (window.SF_TEXTES, key = the English text). A text without a
// translation stays in English. Placeholders: {n} in the text, its value in
// the second argument ({n: 3}).
sf.t = function (texte, valeurs) {
  var textes = window.SF_TEXTES || {};
  var traduit = Object.prototype.hasOwnProperty.call(textes, texte) && textes[texte] ? textes[texte] : texte;
  if (valeurs) {
    for (var nom in valeurs) {
      traduit = traduit.split("{" + nom + "}").join(String(valeurs[nom]));
    }
  }
  return traduit;
};

// Text put in an HTML attribute: quotes and brackets escaped.
sf.esc = function (texte) {
  return String(texte)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
};

// Name of a scan status (FINISHED, RUNNING...): the code stays in English
// in the page's logic, only its display is translated.
sf.statut = function (code) {
  var noms = {
    "CREATED": sf.t("CREATED"),
    "STARTING": sf.t("STARTING"),
    "STARTED": sf.t("STARTED"),
    "INITIALIZING": sf.t("INITIALIZING"),
    "RUNNING": sf.t("RUNNING"),
    "ABORT-REQUESTED": sf.t("ABORT-REQUESTED"),
    "ABORTED": sf.t("ABORTED"),
    "FINISHED": sf.t("FINISHED"),
    "ERROR-FAILED": sf.t("ERROR-FAILED"),
    "UNKNOWN": sf.t("UNKNOWN")
  };
  return noms[code] || code;
};

// Name of a risk level (HIGH, MEDIUM, LOW, INFO).
sf.risque = function (code) {
  var noms = {
    "HIGH": sf.t("HIGH"),
    "MEDIUM": sf.t("MEDIUM"),
    "LOW": sf.t("LOW"),
    "INFO": sf.t("INFO")
  };
  return noms[code] || code;
};

document.addEventListener("DOMContentLoaded", () => {
  if (typeof alertify === "object" && alertify.defaults && alertify.defaults.glossary) {
    alertify.defaults.glossary.ok = sf.t("OK");
    alertify.defaults.glossary.cancel = sf.t("Cancel");
  }
});

sf.replace_sfurltag = function (data) {
  if (data.toLowerCase().indexOf("&lt;sfurl&gt;") >= 0) {
    data = data.replace(
      RegExp("&lt;sfurl&gt;(.*)&lt;/sfurl&gt;", "img"),
      "<a target=_new href='$1'>$1</a>"
    );
  }
  if (data.toLowerCase().indexOf("<sfurl>") >= 0) {
    data = data.replace(
      RegExp("<sfurl>(.*)</sfurl>", "img"),
      "<a target=_new href='$1'>$1</a>"
    );
  }
  return data;
};

sf.remove_sfurltag = function (data) {
  if (data.toLowerCase().indexOf("&lt;sfurl&gt;") >= 0) {
    data = data
      .toLowerCase()
      .replace("&lt;sfurl&gt;", "")
      .replace("&lt;/sfurl&gt;", "");
  }
  if (data.toLowerCase().indexOf("<sfurl>") >= 0) {
    data = data.toLowerCase().replace("<sfurl>", "").replace("</sfurl>", "");
  }
  return data;
};

sf.search = function (scan_id, value, type, postFunc) {
  sf.fetchData(
    docroot + "/search",
    { id: scan_id, eventType: type, value: value },
    postFunc
  );
};

sf.deleteScan = function(scan_id, callback) {
    var req = $.ajax({
      type: "GET",
      url: docroot + "/scandelete?id=" + scan_id
    });
    req.done(function() {
        alertify.success('<i class="glyphicon glyphicon-ok-circle"></i> <b>' + sf.t("Scans Deleted") + '</b><br/><br/>' + scan_id.replace(/,/g, "<br/>"));
        sf.log(sf.t("Deleted scans:") + " " + scan_id);
        callback();
    });
    req.fail(function (hr, textStatus, errorThrown) {
        alertify.error('<i class="glyphicon glyphicon-minus-sign"></i> <b>' + sf.t("Error") + '</b><br/></br>' + hr.responseText);
        sf.log(sf.t("Error deleting scans:") + " " + scan_id + ": " + hr.responseText);
    });
};

sf.stopScan = function(scan_id, callback) {
    var req = $.ajax({
      type: "GET",
      url: docroot + "/stopscan?id=" + scan_id
    });
    req.done(function() {
        alertify.success('<i class="glyphicon glyphicon-ok-circle"></i> <b>' + sf.t("Scans Aborted") + '</b><br/><br/>' + scan_id.replace(/,/g, "<br/>"));
        sf.log(sf.t("Aborted scans:") + " " + scan_id);
        callback();
    });
    req.fail(function (hr, textStatus, errorThrown) {
        alertify.error('<i class="glyphicon glyphicon-minus-sign"></i> <b>' + sf.t("Error") + '</b><br/><br/>' + hr.responseText);
        sf.log(sf.t("Error stopping scans:") + " " + scan_id + ": " + hr.responseText);
    });
};

sf.fetchData = function (url, postData, postFunc) {
  var req = $.ajax({
    type: "POST",
    url: url,
    data: postData,
    cache: false,
    dataType: "json",
  });

  req.done(postFunc);
  req.fail(function (hr, status) {
      alertify.error('<i class="glyphicon glyphicon-minus-sign"></i> <b>' + sf.t("Error") + '</b><br/>' + status);
  });
};

/*
sf.simpleTable = function(id, data, cols, linkcol=null, linkstring=null, sortable=true, rowfunc=null) {
	var table = "<table id='" + id + "' ";
	table += "class='table table-bordered table-striped tablesorter'>";
	table += "<thead><tr>";
	for (var i = 0; i < cols.length; i++) {
		table += "<th>" + cols[i] + "</th>";
	}
	table += "</tr></thead><tbody>";

	for (var i = 1; i < data.length; i++) {
		table += "<tr>";
		for (var c = 0; c < data[i].length; c++) {
			if (c == linkcol) {
				if (linkstring.indexOf("%%col") > 0) {
				}
				table += "<td>" + <a class='link' onClick='" + linkstring + "'>";
				table += data[i][c] + "</a></td>"
			} else {
				table += "<td>" + data[i][c] + "</td>";
			}
		}
		table += "</tr>";
	}
	table += "</tbody></table>";

	return table;
}

*/

sf.updateTooltips = function () {
  $(document).ready(function () {
    if ($("[rel=tooltip]").length) {
      $("[rel=tooltip]").tooltip({ container: "body" });
    }
  });
};

sf.log = function (message) {
  if (typeof console == "object" && typeof console.log == "function") {
    var currentdate = new Date();
    var pad = function (n) {
      return ("0" + n).slice(-2);
    };
    var datetime =
      currentdate.getFullYear() +
      "-" +
      pad(currentdate.getMonth() + 1) +
      "-" +
      pad(currentdate.getDate()) +
      " " +
      pad(currentdate.getHours()) +
      ":" +
      pad(currentdate.getMinutes()) +
      ":" +
      pad(currentdate.getSeconds());
    console.log("[" + datetime + "] " + message);
  }
};

// On a narrow screen (a phone), tables of more than four columns are shown
// as cards, one per row (CSS class sf-cartes in spiderfoot.css). Each cell
// gets the title of its column in data-label, read from the table header,
// so the card can say what each value is. Tables are built on the fly by
// the pages, hence the observer.
(function () {
  var NARROW = "(max-width: 767px)";

  function labelTable(table) {
    var heads = table.querySelectorAll("thead tr:first-child th");
    if (heads.length <= 4) {
      return;
    }
    var titles = [];
    for (var h = 0; h < heads.length; h++) {
      titles.push(heads[h].textContent.trim());
    }
    table.classList.add("sf-cartes");
    var rows = table.querySelectorAll("tbody tr");
    for (var r = 0; r < rows.length; r++) {
      var cells = rows[r].children;
      for (var c = 0; c < cells.length; c++) {
        if (!cells[c].hasAttribute("data-label")) {
          cells[c].setAttribute("data-label", titles[c] || "");
        }
      }
    }
  }

  function labelAll() {
    if (!window.matchMedia(NARROW).matches) {
      return;
    }
    var tables = document.querySelectorAll("#mainbody table");
    for (var t = 0; t < tables.length; t++) {
      labelTable(tables[t]);
    }
  }

  var pending = false;
  function schedule() {
    if (pending) {
      return;
    }
    pending = true;
    window.setTimeout(function () {
      pending = false;
      labelAll();
    }, 50);
  }

  document.addEventListener("DOMContentLoaded", function () {
    labelAll();
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
    window.matchMedia(NARROW).addListener(schedule);
  });
})();
