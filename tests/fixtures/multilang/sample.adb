with Ada.Text_IO; use Ada.Text_IO;

package body Flight_Controller is

   function Calculate_Altitude (Pressure : Float) return Float is
   begin
      return (1013.25 - Pressure) * 30.0;
   end Calculate_Altitude;

   procedure Adjust_Throttle (Target_Speed : Float; Current_Speed : Float) is
      Diff : Float;
   begin
      Diff := Target_Speed - Current_Speed;
      if Diff > 0.0 then
         Put_Line("Increasing throttle");
      else
         Put_Line("Decreasing throttle");
      end if;
   end Adjust_Throttle;

end Flight_Controller;
