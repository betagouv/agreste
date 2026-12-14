(function () {
  "use strict";

  var MESSAGE_CLASS = "nomenclature-modality-message";
  var ERROR_CLASS = "nomenclature-modality-message--error";
  var WARNING_CLASS = "nomenclature-modality-message--warning";

  function i18n() {
    if (window.NOMENCLATURE_MODALITIES_I18N) {
      return window.NOMENCLATURE_MODALITIES_I18N;
    }
    var el = document.getElementById("nomenclature-modalities-i18n");
    if (el) {
      window.NOMENCLATURE_MODALITIES_I18N = JSON.parse(el.textContent);
      return window.NOMENCLATURE_MODALITIES_I18N;
    }
    return {};
  }

  function format(template, vars) {
    return String(template || "").replace(/%\((\w+)\)s/g, function (_, key) {
      return vars[key] != null ? String(vars[key]) : "";
    });
  }

  function lockHeadings(node) {
    if (!(node instanceof Element)) {
      return;
    }
    var inputs = [];
    if (node.matches("input.column-heading") && node.closest(".nomenclature-modalities")) {
      inputs.push(node);
    }
    node.querySelectorAll(".nomenclature-modalities input.column-heading").forEach(function (input) {
      inputs.push(input);
    });
    inputs.forEach(function (input) {
      input.readOnly = true;
      input.tabIndex = -1;
    });
  }

  function parseCode(code) {
    if (!code) {
      return null;
    }
    var parts = code.split(".");
    var parsed = [];
    for (var i = 0; i < parts.length; i++) {
      var part = parts[i];
      if (!/^[\x00-\x7F]*$/.test(part) || !/^\d+$/.test(part)) {
        return null;
      }
      parsed.push(parseInt(part, 10));
    }
    return parsed;
  }

  function formatCode(parsed) {
    return parsed.join(".");
  }

  function codeKey(parsed) {
    return parsed.join(".");
  }

  function compareCodes(a, b) {
    var n = Math.min(a.length, b.length);
    for (var i = 0; i < n; i++) {
      if (a[i] < b[i]) {
        return -1;
      }
      if (a[i] > b[i]) {
        return 1;
      }
    }
    if (a.length < b.length) {
      return -1;
    }
    if (a.length > b.length) {
      return 1;
    }
    return 0;
  }

  function cellInput(row, columnIndex) {
    var cell = row.children[columnIndex];
    if (!cell) {
      return null;
    }
    return cell.querySelector("input:not([type='hidden'])");
  }

  function setMessage(input, text, kind) {
    var cell = input.closest("td");
    if (!cell) {
      return;
    }
    var existing = cell.querySelector("." + MESSAGE_CLASS);
    if (!text) {
      if (existing) {
        existing.remove();
      }
      return;
    }
    if (!existing) {
      existing = document.createElement("div");
      existing.className = MESSAGE_CLASS;
      existing.setAttribute("role", "status");
      cell.appendChild(existing);
    }
    existing.textContent = text;
    existing.classList.toggle(ERROR_CLASS, kind === "error");
    existing.classList.toggle(WARNING_CLASS, kind === "warning");
  }

  function clearRowMessages(row) {
    var codeInput = cellInput(row, 1);
    var nameInput = cellInput(row, 2);
    if (codeInput) {
      setMessage(codeInput, "", "error");
    }
    if (nameInput) {
      setMessage(nameInput, "", "error");
    }
  }

  function validateTable(table) {
    var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));
    var msgs = i18n();
    var entries = [];

    rows.forEach(function (row, index) {
      var codeInput = cellInput(row, 1);
      var nameInput = cellInput(row, 2);
      if (!codeInput || !nameInput) {
        return;
      }
      var code = (codeInput.value || "").trim();
      var name = (nameInput.value || "").trim();
      entries.push({
        row: row,
        index: index,
        line: index + 1,
        codeInput: codeInput,
        nameInput: nameInput,
        code: code,
        name: name,
        parsed: parseCode(code),
      });
    });

    var seen = {};
    var previous = null;

    entries.forEach(function (entry) {
      clearRowMessages(entry.row);

      if (!entry.code && !entry.name) {
        return;
      }

      if (!entry.name) {
        setMessage(entry.nameInput, msgs.required || "This field is required.", "error");
      }

      if (!entry.code) {
        setMessage(entry.codeInput, msgs.required || "This field is required.", "error");
        return;
      }

      if (entry.parsed === null) {
        setMessage(
          entry.codeInput,
          format(msgs.malformed, { line: entry.line, code: entry.code }),
          "error"
        );
        return;
      }

      var key = codeKey(entry.parsed);
      if (Object.prototype.hasOwnProperty.call(seen, key)) {
        setMessage(
          entry.codeInput,
          format(msgs.duplicate, {
            line: entry.line,
            code: entry.code,
            earlier: seen[key],
          }),
          "error"
        );
        return;
      }

      if (previous !== null && compareCodes(entry.parsed, previous.parsed) <= 0) {
        setMessage(
          entry.codeInput,
          format(msgs.outOfOrder, {
            line: entry.line,
            code: entry.code,
            earlier: previous.line,
            earlier_code: previous.code,
          }),
          "error"
        );
        return;
      }

      if (entry.parsed.length > 1) {
        var parent = entry.parsed.slice(0, -1);
        var parentKey = codeKey(parent);
        if (!Object.prototype.hasOwnProperty.call(seen, parentKey)) {
          setMessage(
            entry.codeInput,
            format(msgs.missingParent, {
              line: entry.line,
              code: entry.code,
              parent: formatCode(parent),
            }),
            "warning"
          );
        }
      }

      seen[key] = entry.line;
      previous = { parsed: entry.parsed, line: entry.line, code: entry.code };
    });
  }

  function validateAll() {
    document.querySelectorAll(".nomenclature-modalities").forEach(validateTable);
  }

  function shouldValidateAddedNode(node) {
    if (!(node instanceof Element)) {
      return false;
    }
    if (node.classList.contains(MESSAGE_CLASS)) {
      return false;
    }
    return Boolean(
      node.matches(".nomenclature-modalities, .nomenclature-modalities *") ||
        node.querySelector(".nomenclature-modalities")
    );
  }

  function start() {
    lockHeadings(document.body);
    validateAll();

    document.body.addEventListener("input", function (event) {
      var target = event.target;
      if (!(target instanceof Element)) {
        return;
      }
      var table = target.closest(".nomenclature-modalities");
      if (table) {
        validateTable(table);
      }
    });

    var observer = new MutationObserver(function (records) {
      var needsValidate = false;
      records.forEach(function (record) {
        record.addedNodes.forEach(function (node) {
          lockHeadings(node);
          if (shouldValidateAddedNode(node)) {
            needsValidate = true;
          }
        });
      });
      if (needsValidate) {
        validateAll();
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
