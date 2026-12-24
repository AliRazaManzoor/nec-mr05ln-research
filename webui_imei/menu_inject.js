
/* MR05LN WebUI extension: IMEI repair entry under Maintenance. */
(function () {
    function addImeiRepairMenu() {
        var pane = document.getElementById('sub_pane4');
        if (!pane || document.getElementById('imei_repair_menu_link')) {
            return;
        }
        var link = document.createElement('a');
        link.id = 'imei_repair_menu_link';
        link.href = '/common/imei_repair.cgi';
        var icon = document.createElement('img');
        icon.src = '/common/menu_dot.gif';
        icon.alt = '';
        link.appendChild(icon);
        link.appendChild(document.createTextNode('IMEI repair'));
        var br = document.createElement('br');
        if (pane.firstChild) {
            pane.insertBefore(br, pane.firstChild);
            pane.insertBefore(link, br);
        } else {
            pane.appendChild(link);
            pane.appendChild(br);
        }
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', addImeiRepairMenu, false);
    } else {
        addImeiRepairMenu();
    }
})();
