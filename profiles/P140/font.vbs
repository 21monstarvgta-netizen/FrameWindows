Set sw=GetObject(,"SldWorks.Application")
If Not sw.RunMacro(WScript.Arguments(0),"WindowFont","main") Then WScript.Quit 1
