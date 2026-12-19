Option Explicit
Dim sw,d,v,t,match,r,n,qty,mm,sums(2),cuts(2),vals,rows,sec,k,ref
Set sw=GetObject(,"SldWorks.Application")
Set d=sw.ActiveDoc
If d.GetType<>3 Then WScript.Quit 2
If Left(d.GetCurrentSheet.GetName,5)<>"ОКНА_" Then WScript.Quit 3
Set v=d.GetFirstView
Set t=v.GetFirstTableAnnotation
Do Until t Is Nothing
 If t.Type=2 And (t.ColumnCount=7 Or t.ColumnCount=6) Then Exit Do
 Set t=t.GetNext
Loop
If t Is Nothing Then WScript.Quit 4
If t.ColumnCount=7 And t.DisplayedText(0,5)<>"Нарезка" Then WScript.Quit 5
match=False
Set v=v.GetNextView
Do Until v Is Nothing
 ref=v.GetReferencedModelName
 If StrComp(ref,WScript.Arguments(0),1)=0 Then match=True
 Set v=v.GetNextView
Loop
If Not match Then WScript.Quit 6
Set vals=CreateObject("Scripting.Dictionary")
Dim split17,early17,seenMain17
split17=-1:early17=-1:seenMain17=False
sec=0
For r=3 To t.RowCount-1
 If IsSection(t.DisplayedText(r,0)) Then
  If InStr(1,t.DisplayedText(r,0),"PDP340-45",1)>0 Or seenMain17 Then
   sec=2
  Else
   sec=1:seenMain17=True
  End If
 Else
  mm=NumberIn(t.DisplayedText(r,2))
  qty=NumberIn(t.DisplayedText(r,3))
  If mm>0 And qty>0 Then
   If sec=0 Then
    early17=r:sec=2
   ElseIf sec=1 And cuts(1)=12 Then
    split17=r:sec=2
   End If
   sums(sec)=sums(sec)+mm*qty
   cuts(sec)=cuts(sec)+qty
   vals.Add r,Metres(mm,qty)
  ElseIf seenMain17 And qty>0 Then
   WScript.Quit 8
  End If
 End If
Next
If cuts(1)<>12 Then WScript.Quit 9
If cuts(2)=0 And NumberIn(t.DisplayedText(2,4))>0 Then WScript.Quit 9
If t.ColumnCount=6 Then
 If InStr(1,t.DisplayedText(1,0),"профил",1)=0 Then WScript.Quit 10
 If t.GetColumnType(4)<>0 Then
  If Not t.SetColumnType(4,0) Then WScript.Quit 11
 End If
 If Not t.InsertColumn2(2,5,"Нарезка",0) Then WScript.Quit 12
 t.Text(0,4)="Всего, м"
 t.Text(0,5)="Нарезка"
 Dim ok,fmt
 Set fmt=t.GetTextFormat
 fmt.CharHeightInPts=18
 ok=t.SetTextFormat(False,fmt)
 ok=t.SetColumnWidth(5,0.025,0)
 For r=3 To t.RowCount-1
  If IsSection(t.DisplayedText(r,0)) Then Exit For
  If NumberIn(t.DisplayedText(r,2))=0 Then t.Text(r,4)="-"
 Next
End If
For Each k In vals.Keys
 t.Text(CLng(k),4)=CStr(vals(k))
Next
For n=1 To 2
 If IsEmpty(cuts(n)) Then cuts(n)=0
 t.Text(n,4)=CStr(Metres(sums(n),1))
 t.Text(n,5)=CStr(cuts(n))
Next
If split17>=0 Then AddDividerTitle17 t,split17
If early17>=0 Then AddDividerTitle17 t,early17
d.GraphicsRedraw2
WScript.Echo "OK"
Function IsSection(ByVal value)
  Dim pattern
  Set pattern=New RegExp
  pattern.Global=True
  pattern.Pattern="<[^>]*>"
  IsSection=(InStr(1,Trim(Replace(pattern.Replace(CStr(value),""),ChrW(160)," ")),"Профиль ",1)=1)
End Function

Function NumberIn(ByVal value)
  Dim rx, m, sep
  Set rx=New RegExp
  rx.Global=True
  rx.Pattern="<[^>]*>"
  value=Trim(rx.Replace(CStr(value),""))
  rx.Pattern="^[0-9]+([.,][0-9]+)?"
  Set m=rx.Execute(value)
  NumberIn=0
  If m.Count>0 Then
    sep=Mid(CStr(1.5),2,1)
    NumberIn=CDbl(Replace(Replace(m(0).Value,",",sep),".",sep))
  End If
End Function

Function Metres(ByVal mm,ByVal qty)
  Metres=Round(CDbl(mm)*CDbl(qty)/1000,6)
End Function

Sub AddDividerTitle17(ByVal tbl, ByVal atRow)
  If atRow<0 Or atRow>=tbl.RowCount Then Exit Sub
  If Not tbl.InsertRow(2,atRow) Then Err.Raise 5,"R17","Metres calculated. Check divider heading."
  tbl.MergeCells atRow,0,atRow,tbl.ColumnCount-1
  tbl.Text(atRow,0)="Профиль PDP340-45"
End Sub

