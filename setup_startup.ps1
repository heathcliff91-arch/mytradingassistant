$WshShell = New-Object -ComObject WScript.Shell
$StartupPath = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup"

# Use wildcards to avoid encoding issues with Chinese filenames
$bat_brain = (Get-Item "c:\Users\H\Claude\my_trading_assistant\*AI*.bat").FullName
$bat_bot = (Get-Item "c:\Users\H\Claude\my_trading_assistant\*Telegram*.bat").FullName

# Cathy AI Brain
$Shortcut1 = $WshShell.CreateShortcut("$StartupPath\Cathy_AI_Brain.lnk")
$Shortcut1.TargetPath = $bat_brain
$Shortcut1.WorkingDirectory = "c:\Users\H\Claude\my_trading_assistant"
$Shortcut1.Save()

# Cathy Telegram Bot
$Shortcut2 = $WshShell.CreateShortcut("$StartupPath\Cathy_Telegram_Bot.lnk")
$Shortcut2.TargetPath = $bat_bot
$Shortcut2.WorkingDirectory = "c:\Users\H\Claude\my_trading_assistant"
$Shortcut2.Save()

Write-Host "Auto-start shortcuts created successfully."
