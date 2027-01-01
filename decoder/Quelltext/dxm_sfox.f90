program dxm_sfox

! SuperFox-Empfänger für DX Expedition.
!
! Liest eine Aufnahme (WAV, 12000 Hz, 16 Bit, ein Kanal, eine FT8-Periode von 15 s) und gibt aus, was eine
! Fox-Station in ihrer SuperFox-Sendung schickt. Dekodiert wird mit dem unveränderten Quelltext von WSJT-X
! (lib/superfox: sfrx_sub und alles, was es aufruft); dieses Programm liest nur die Datei und ruft ihn auf.
!
! Aufruf:   dxm_sfox datei.wav [SyncHz] [ToleranzHz]
!           SyncHz: unterster Ton der SuperFox-Sendung, üblich 750.  ToleranzHz: Suchbereich, Vorgabe 50.
! Ausgabe:  je Nachricht eine Zeile wie in WSJT-X   hhmmss dB DT Hz ~  NACHRICHT
!           dazu   hhmmss dB DT Hz ~  $VERIFY$ FOXRUFZEICHEN 123456   (Prüfzahl der Fox-Station)
!           am Schluss   ENDE
! Heißt die Datei jjmmtt_hhmmss.wav, stehen Datum und Zeit daraus in der Ausgabe.

  use sfox_mod, only: NMAX
  implicit none
  integer*2 iwave(NMAX)
  integer ihdr(11)
  integer narg,nfqso,ntol,nyymmdd,nutc,nz,ios,ios2,n
  integer*8 groesse
  character*400 fname,arg

  narg=command_argument_count()
  if(narg.lt.1) then
     print '(a)','Aufruf: dxm_sfox datei.wav [SyncHz] [ToleranzHz]'
     stop
  endif
  call get_command_argument(1,fname)
  nfqso=750
  ntol=50
  if(narg.ge.2) then
     call get_command_argument(2,arg)
     read(arg,*,iostat=ios) nfqso
     if(ios.ne.0) nfqso=750
  endif
  if(narg.ge.3) then
     call get_command_argument(3,arg)
     read(arg,*,iostat=ios) ntol
     if(ios.ne.0) ntol=50
  endif

  iwave=0
  open(10,file=trim(fname),status='old',access='stream',iostat=ios)
  if(ios.ne.0) then
     print '(a)','FEHLER Datei nicht lesbar'
     stop 1
  endif
  inquire(unit=10,size=groesse)
  n=int(min(int(NMAX,8),(groesse-44)/2))             ! kürzere Aufnahme: der Rest bleibt still
  if(n.lt.12000) then
     close(10)
     print '(a)','FEHLER Aufnahme zu kurz'
     stop 1
  endif
  read(10,iostat=ios) ihdr,iwave(1:n)
  close(10)

  nyymmdd=-1                                           ! ohne Zeit im Dateinamen: jetzt
  nutc=0
  nz=len_trim(fname)
  if(nz.ge.17) then
     if(fname(nz-3:nz).eq.'.wav' .and. fname(nz-10:nz-10).eq.'_') then
        read(fname(nz-16:nz-11),*,iostat=ios) nyymmdd
        read(fname(nz-9:nz-4),*,iostat=ios2) nutc
        if(ios.ne.0 .or. ios2.ne.0) then
           nyymmdd=-1
           nutc=0
        endif
     endif
  endif

  call sfrx_sub(nyymmdd,nutc,nfqso,ntol,iwave)
  print '(a)','ENDE'

end program dxm_sfox

! Das folgende Unterprogramm steht unverändert in WSJT-X, lib/wsprcode/wspr_old_subs.f90. Die Datei dort zieht den
! alten WSPR-Teil mit hinein; gebraucht wird für SuperFox nur dieses eine (Locator einer CQ-Nachricht).

subroutine unpackgrid(ng,grid)

  parameter (NGBASE=180*180)
  character grid*4,grid6*6,digit*10
  data digit/'0123456789'/

  grid='    '
  if(ng.ge.32400) go to 10
  dlat=mod(ng,180)-90
  dlong=(ng/180)*2 - 180 + 2
  call deg2grid(dlong,dlat,grid6)
  grid=grid6(1:4) !XXX explicitly truncate this -db
  go to 100

10 n=ng-NGBASE-1
  if(n.ge.1 .and.n.le.30) then
     grid(1:1)='-'
     grid(2:2)=char(48+n/10)
     grid(3:3)=char(48+mod(n,10))
  else if(n.ge.31 .and.n.le.60) then
     n=n-30
     grid(1:2)='R-'
     grid(3:3)=char(48+n/10)
     grid(4:4)=char(48+mod(n,10))
  else if(n.eq.61) then
     grid='RO'
  else if(n.eq.62) then
     grid='RRR'
  else if(n.eq.63) then
     grid='73'
  endif

100 return
end subroutine unpackgrid
