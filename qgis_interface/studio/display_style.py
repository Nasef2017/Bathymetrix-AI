"""Shared visual choices;never scientific mask parameters."""
FILL_OPACITY=0.25
WATER_COLOR='#2878d0'
OSW_COLOR='#e8c55a'
def action_style(button,role='primary'):
    if button.property('actionRole')==role:return
    button.setProperty('actionRole',role)
    colors={'primary':('#176fc0','#ffffff','#115697'),'pause':('#f3a333','#3e2908','#d8891c'),'pausing':('#fde5a6','#794b08','#fde5a6'),'resume':('#188353','#ffffff','#11633e')}
    bg,fg,pressed=colors[role]
    disabled=('background:#fde5a6;color:#794b08' if role=='pausing' else 'background:#e3e8ef;color:#8894a5')
    button.setStyleSheet('QPushButton {background:'+bg+';color:'+fg+';font-weight:600;border:1px solid '+bg+'} QPushButton:pressed {background:'+pressed+'} QPushButton:disabled {'+disabled+';border:1px solid #d5dce5}')
